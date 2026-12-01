"""Bitácora de auditoría (tabla erp.auditoria).

Registra quién hizo qué, con qué herramienta y parámetros, la decisión y su
justificación. Usa los campos del registro de cumplimiento de M8.3.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import psycopg

from backend.policy.access import Usuario


def hash_entrada(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def registrar(
    conn: psycopg.Connection,
    usuario: Usuario | None,
    tipo_evento: str,
    *,
    herramienta: str | None = None,
    parametros: dict[str, Any] | None = None,
    decision: str | None = None,
    justificacion: str | None = None,
    entrada: str | None = None,
    supervision_humana: bool = False,
    aprobado_por: int | None = None,
    detalle: dict[str, Any] | None = None,
) -> int:
    """Inserta un evento en su propia transacción y regresa su id."""
    with conn.transaction():
        fila = conn.execute(
            """INSERT INTO erp.auditoria (usuario_id, rol, tipo_evento, entrada_hash, herramienta,
                   parametros, decision, supervision_humana, aprobado_por, justificacion, detalle)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                usuario.id if usuario else None,
                usuario.rol if usuario else None,
                tipo_evento,
                hash_entrada(entrada) if entrada else None,
                herramienta,
                json.dumps(parametros, ensure_ascii=False, default=str) if parametros else None,
                decision,
                supervision_humana,
                aprobado_por,
                justificacion,
                json.dumps(detalle, ensure_ascii=False, default=str) if detalle else None,
            ),
        ).fetchone()
    return fila[0]
