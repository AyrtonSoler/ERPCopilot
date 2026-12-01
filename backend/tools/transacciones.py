"""Propuestas de transacción y registro de sus ejecutores.

Proponer (herramienta que llama el LLM): el código resuelve entidades dentro
del alcance, arma lo que se escribirá (`payload`) y valida reglas de negocio
(existencias, crédito, saldos, rangos). Se guarda en
`erp.transacciones_pendientes` con estatus `pendiente` y se audita. **Nada se
escribe en el ERP aquí.**

Ejecutar: solo `backend/tools/aprobacion.py`, cuando el usuario aprueba la
tarjeta (`POST /transacciones/{id}/aprobar`). Cada tipo registra con
`@ejecutor` dos funciones: `validar` (las mismas reglas de la propuesta,
reevaluadas con los datos del momento) y `ejecutar` (las escrituras). No hay
herramienta para aprobar: el modelo no puede ejecutar nada.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import psycopg
from pydantic import BaseModel, Field

from backend.db import auditoria
from backend.policy.access import Politicas, Usuario
from backend.tools.base import Contexto


class Validacion(BaseModel):
    regla: str
    ok: bool
    detalle: str


class PropuestaTransaccion(BaseModel):
    id: str = Field(description="Identificador de la transacción pendiente.")
    tipo: str
    estatus: str = "pendiente"
    resumen: str
    detalle: dict[str, Any] = Field(description="Lo que se escribirá, visible para el usuario.")
    validaciones: list[Validacion]
    ejecutable: bool = Field(description="True si todas las validaciones pasaron.")
    requiere_aprobacion: bool = True
    mensaje: str


def registrar_propuesta(
    ctx: Contexto,
    tipo: str,
    *,
    payload: dict[str, Any],
    detalle: dict[str, Any],
    validaciones: list[Validacion],
    resumen: str,
) -> PropuestaTransaccion:
    """Guarda la propuesta (dentro de la transacción abierta) y la audita."""
    ejecutable = all(v.ok for v in validaciones)
    tid = ctx.conn.execute(
        """INSERT INTO erp.transacciones_pendientes
               (usuario_id, tipo, payload, resumen, detalle, validaciones)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            ctx.usuario.id,
            tipo,
            json.dumps(payload, ensure_ascii=False, default=str),
            resumen,
            json.dumps(detalle, ensure_ascii=False, default=str),
            json.dumps([v.model_dump() for v in validaciones], ensure_ascii=False),
        ),
    ).fetchone()[0]
    auditoria.registrar(
        ctx.conn,
        ctx.usuario,
        "transaccion_propuesta",
        herramienta=tipo,
        parametros=detalle,
        decision="propuesta_valida" if ejecutable else "propuesta_con_fallas",
        justificacion="; ".join(v.detalle for v in validaciones if not v.ok) or None,
        detalle={"transaccion_id": str(tid)},
    )
    if ejecutable:
        mensaje = (
            "Revisa la tarjeta y apruébala para ejecutarla. Nada se escribe sin tu aprobación."
        )
    else:
        mensaje = "La propuesta no pasa todas las validaciones; no se podrá ejecutar así."
    return PropuestaTransaccion(
        id=str(tid),
        tipo=tipo,
        resumen=resumen,
        detalle=detalle,
        validaciones=validaciones,
        ejecutable=ejecutable,
        mensaje=mensaje,
    )


# --------------------------------------------------------------------- ejecución
Validador = Callable[[psycopg.Connection, Usuario, Politicas, dict[str, Any]], list[Validacion]]
Escritor = Callable[[psycopg.Connection, Usuario, dict[str, Any], str], dict[str, Any]]


@dataclass(frozen=True)
class Ejecutor:
    """Cómo revalidar y ejecutar un tipo de transacción aprobada.

    `validar(conn, usuario, politicas, payload)` corre dentro de la transacción
    de ejecución, con la identidad declarada (RLS) y los candados tomados.
    `ejecutar(conn, usuario, payload, transaccion_id)` hace las escrituras y
    regresa lo que se escribió (folio, ids) para la respuesta y la bitácora.
    """

    tipo: str
    area: str
    validar: Validador
    ejecutar: Escritor


EJECUTORES: dict[str, Ejecutor] = {}


def ejecutor(tipo: str, *, area: str, validar: Validador) -> Callable[[Escritor], Escritor]:
    """Registra la función que escribe una transacción aprobada de `tipo`."""

    def registrar(fn: Escritor) -> Escritor:
        if tipo in EJECUTORES:
            raise ValueError(f"ejecutor duplicado: {tipo}")
        EJECUTORES[tipo] = Ejecutor(tipo, area, validar, fn)
        return fn

    return registrar


def candado(conn: psycopg.Connection, *partes: object) -> None:
    """Candado de la transacción sobre una entidad (cliente, factura, existencia)
    para que dos aprobaciones simultáneas no validen contra el mismo saldo."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (":".join(map(str, partes)),))
