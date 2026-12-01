"""Registro de cumplimiento de cada turno del copiloto (campos de M8.3).

Por turno se guarda un evento `turno` en `erp.auditoria`:

| Campo M8.3            | Dónde                                                    |
| --------------------- | -------------------------------------------------------- |
| quién preguntó        | usuario_id, rol                                          |
| entrada               | entrada_hash (SHA-256; el texto no se guarda)            |
| herramientas usadas   | herramienta (lista) y parametros (llamadas con args)     |
| decisión              | decision: tipo de pregunta / resultado                   |
| supervisión humana    | supervision_humana: true si se propuso una transacción   |
| quién aprobó          | aprobado_por (lo llena la aprobación, Fase 6)            |
| justificación         | justificacion: motivo de rechazo o del enrutamiento      |
| costo y desempeño     | detalle: tokens, costo USD, modelos, latencia, pasos     |

Cada llamada a herramienta deja además su propio evento `herramienta`
(backend/tools/ejecucion.py) y cada propuesta su `transaccion_propuesta`.
"""

from __future__ import annotations

import logging
from typing import Any

import psycopg

from backend.copilot.eventos import UsoTurno
from backend.db import auditoria
from backend.policy.access import Usuario

log = logging.getLogger(__name__)


def registrar_turno(
    conn: psycopg.Connection,
    usuario: Usuario,
    *,
    entrada: str,
    conversacion_id: str,
    pregunta: str | None,
    especialista: str | None,
    llamadas: list[dict[str, Any]],
    uso: UsoTurno,
    latencia_ms: int,
    pasos: int,
    decision: str,
    justificacion: str | None = None,
    verificacion: dict[str, Any] | None = None,
) -> int | None:
    """Guarda el turno. Un fallo de auditoría se registra en log pero no
    interrumpe la respuesta ya entregada."""
    try:
        return auditoria.registrar(
            conn,
            usuario,
            "turno",
            herramienta=",".join(sorted({c["nombre"] for c in llamadas})) or None,
            parametros={"llamadas": llamadas} if llamadas else None,
            decision=decision,
            justificacion=justificacion,
            entrada=entrada,
            supervision_humana=any(c.get("transaccion") for c in llamadas),
            detalle={
                "conversacion_id": conversacion_id,
                "pregunta": pregunta,
                "especialista": especialista,
                "pasos": pasos,
                "latencia_ms": latencia_ms,
                "uso": uso.model_dump(),
                "verificacion": verificacion or {},
            },
        )
    except psycopg.Error:
        log.exception("no se pudo auditar el turno %s", conversacion_id)
        return None
