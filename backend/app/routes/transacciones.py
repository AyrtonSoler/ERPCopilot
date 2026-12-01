"""Transacciones propuestas por el copiloto: consultar, aprobar y rechazar.

La aprobación es un clic del usuario en la tarjeta, nunca una decisión del
modelo. Se ejecuta con la identidad de la sesión (el JWT de la app) y pasa
por `backend/tools/aprobacion.py`, que revalida y audita.
"""

from __future__ import annotations

from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Body, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from backend.app.auth import UsuarioActual
from backend.policy.access import PermisoDenegado
from backend.tools import aprobacion
from backend.tools.aprobacion import (
    Estatus,
    Transaccion,
    TransaccionNoEncontrada,
    TransaccionYaResuelta,
)

router = APIRouter(prefix="/transacciones", tags=["transacciones"])


class Rechazo(BaseModel):
    motivo: str | None = Field(default=None, max_length=300)


def _conflicto(codigo: str, t: Transaccion) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        {"codigo": codigo, "mensaje": t.mensaje or f"La transacción está {t.estatus}.",
         "transaccion": t.model_dump(mode="json")},
    )  # fmt: skip


async def _correr(request: Request, fn, *args: Any) -> Transaccion:
    def tarea():
        with request.app.state.conectar() as conn:
            return fn(conn, *args)

    try:
        return await anyio.to_thread.run_sync(tarea)
    except TransaccionNoEncontrada as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except TransaccionYaResuelta as e:
        raise _conflicto("ya_resuelta", e.transaccion) from e
    except PermisoDenegado as e:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, {"codigo": e.codigo.value, "mensaje": e.mensaje}
        ) from e


@router.get("", response_model=list[Transaccion])
async def listar(
    usuario: UsuarioActual,
    request: Request,
    estatus: Estatus | None = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Transaccion]:
    """Tus transacciones propuestas, de la más reciente a la más antigua."""

    def tarea():
        with request.app.state.conectar() as conn:
            return aprobacion.listar(conn, usuario, estatus, limite)

    return await anyio.to_thread.run_sync(tarea)


@router.get("/{transaccion_id}", response_model=Transaccion)
async def obtener(transaccion_id: str, usuario: UsuarioActual, request: Request) -> Transaccion:
    """Una transacción tuya (la de otro usuario responde 404, exista o no)."""
    return await _correr(request, aprobacion.obtener, usuario, transaccion_id)


@router.post("/{transaccion_id}/aprobar", response_model=Transaccion)
async def aprobar(transaccion_id: str, usuario: UsuarioActual, request: Request) -> Transaccion:
    """Revalida y ejecuta la transacción. 200 si se escribió; 409 si ya estaba
    resuelta, venció o la revalidación no pasó (la respuesta trae las
    validaciones vigentes); 403 si el rol ya no puede ejecutarla."""
    t = await _correr(
        request, aprobacion.aprobar, usuario, request.app.state.politicas, transaccion_id
    )
    if t.estatus != "aprobada":
        raise _conflicto(t.estatus, t)
    return t


@router.post("/{transaccion_id}/rechazar", response_model=Transaccion)
async def rechazar(
    transaccion_id: str,
    usuario: UsuarioActual,
    request: Request,
    cuerpo: Annotated[Rechazo | None, Body()] = None,
) -> Transaccion:
    """Descarta la propuesta; no se escribe nada en el ERP."""
    motivo = cuerpo.motivo if cuerpo else None
    return await _correr(request, aprobacion.rechazar, usuario, transaccion_id, motivo)
