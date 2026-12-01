"""Propuestas de transacción: se validan y se guardan, **nunca se ejecutan aquí**.

El LLM propone un objeto Pydantic; el código resuelve entidades dentro del
alcance y valida reglas de negocio (existencias, crédito, saldos, rangos). El
resultado se guarda en `erp.transacciones_pendientes` con estatus `pendiente`
y se registra en la bitácora. La ejecución ocurre solo cuando el usuario
aprueba la tarjeta en la interfaz (Fase 6); no existe herramienta para aprobar.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from backend.db import auditoria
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
        """INSERT INTO erp.transacciones_pendientes (usuario_id, tipo, payload, validaciones)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        (
            ctx.usuario.id,
            tipo,
            json.dumps(payload, ensure_ascii=False, default=str),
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
