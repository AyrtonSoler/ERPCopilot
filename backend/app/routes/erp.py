"""Pantallas del ERP simulado y tablero de inicio."""

from __future__ import annotations

from typing import Annotated

import anyio
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from backend.app.auth import UsuarioActual
from backend.app.inicio import Inicio, tablero
from backend.app.pantallas import (
    PantallaMenu,
    ResultadoPantalla,
    catalogos_de_filtros,
    consultar_pantalla,
    pantallas_para,
)
from backend.policy.access import PermisoDenegado
from backend.semantic.compiler import ConsultaInvalida
from backend.semantic.models import ConsultaEstructurada
from backend.tools import tablero as tablero_personal
from backend.tools.base import NoEncontrado

router = APIRouter(prefix="/erp", tags=["erp"])

PARAMETROS_RESERVADOS = {"pagina", "por_pagina"}


@router.get("/pantallas", response_model=list[PantallaMenu])
async def listar_pantallas(usuario: UsuarioActual, request: Request) -> list[PantallaMenu]:
    """Pantallas que el rol puede abrir (menú), con su ruta en el front y sus filtros."""
    st = request.app.state

    def leer() -> list[PantallaMenu]:
        with st.conectar() as conn:
            return pantallas_para(usuario, st.politicas, catalogos_de_filtros(conn))

    return await anyio.to_thread.run_sync(leer)


@router.get("/inicio", response_model=Inicio)
async def inicio(usuario: UsuarioActual, request: Request) -> Inicio:
    """Indicadores clave del rol (ya filtrados por permisos y alcance)."""
    st = request.app.state

    def leer() -> Inicio:
        with st.conectar() as conn:
            return tablero(conn, usuario, st.politicas.rol(usuario).nombre)

    return await anyio.to_thread.run_sync(leer)


class NuevoWidget(BaseModel):
    titulo: str = Field(min_length=1, max_length=80)
    consulta: ConsultaEstructurada
    visual: tablero_personal.Visual = "auto"


@router.post("/tablero", response_model=tablero_personal.Widget, status_code=201)
async def fijar_en_inicio(
    datos: NuevoWidget, usuario: UsuarioActual, request: Request
) -> tablero_personal.Widget:
    """Fija una consulta del copiloto en el inicio ("Fijar en inicio").

    La consulta se valida y ejecuta con los permisos del usuario antes de
    guardarla, igual que si la hubiera pedido en el chat.
    """
    st = request.app.state

    def tarea() -> tablero_personal.Widget:
        with st.conectar() as conn:
            return tablero_personal.guardar(
                conn, usuario, datos.titulo, datos.consulta, datos.visual
            )[0]

    try:
        return await anyio.to_thread.run_sync(tarea)
    except PermisoDenegado as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, e.mensaje) from e
    except (ConsultaInvalida, ValueError) as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e


@router.delete("/tablero/{widget_id}", status_code=204)
async def quitar_de_inicio(widget_id: str, usuario: UsuarioActual, request: Request) -> Response:
    """Quita una gráfica del inicio. Solo las propias (RLS por usuario)."""
    st = request.app.state

    def tarea() -> None:
        with st.conectar() as conn:
            tablero_personal.quitar(conn, usuario, id=widget_id)

    try:
        await anyio.to_thread.run_sync(tarea)
    except NoEncontrado as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.mensaje) from e
    return Response(status_code=204)


@router.get("/{pantalla}", response_model=ResultadoPantalla)
async def pantalla(
    pantalla: str,
    usuario: UsuarioActual,
    request: Request,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ResultadoPantalla:
    """Tabla de una pantalla con filtros en la query string (los mismos que
    genera `navegar_a`, p. ej. `/erp/pedidos?cliente=C0001&atrasados=si`)."""
    st = request.app.state
    filtros = {k: v for k, v in request.query_params.items() if k not in PARAMETROS_RESERVADOS}

    def leer() -> ResultadoPantalla:
        with st.conectar() as conn:
            return consultar_pantalla(
                conn, usuario, st.politicas, pantalla, filtros, pagina, por_pagina
            )

    try:
        return await anyio.to_thread.run_sync(leer)
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pantalla no encontrada.") from e
    except PermisoDenegado as e:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, {"codigo": e.codigo.value, "mensaje": e.mensaje}
        ) from e
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
