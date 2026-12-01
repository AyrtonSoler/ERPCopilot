"""Conexión de la aplicación con la identidad del usuario (para RLS).

La aplicación usa el rol de base `erp_app`, sujeto a las políticas de
backend/db/rls.sql. Antes de cada operación declara, solo para la transacción
en curso, quién pregunta.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from backend.config import get_settings
from backend.policy.access import Nivel, Usuario, cargar_politicas


@retry(
    retry=retry_if_exception_type(psycopg.OperationalError),
    stop=stop_after_attempt(3),
    wait=wait_exponential_jitter(multiplier=0.2, max=2.0),
    reraise=True,
)
def conectar_app(url: str | None = None) -> psycopg.Connection:
    """Conecta como `erp_app`, con hasta 3 intentos y espera exponencial con jitter
    ante fallas transitorias (base reiniciándose, red)."""
    return psycopg.connect(url or get_settings().app_database_url, connect_timeout=5)


def declarar_identidad(conn: psycopg.Connection, usuario: Usuario) -> None:
    """Fija app.rol, app.usuario_id y app.vendedor_id en la transacción actual.

    `app.vendedor_id` solo se fija si el rol tiene alcance P en Ventas; para el
    resto queda vacío y RLS no limita por vendedor (el código ya aplicó los
    demás alcances).
    """
    acceso_ventas = cargar_politicas().acceso(usuario, "ventas")
    vendedor = ""
    if acceso_ventas and acceso_ventas.nivel is Nivel.ALCANCE:
        vendedor = str(int(usuario.alcance["vendedor_id"]))
    conn.execute(
        "SELECT set_config('app.rol', %s, true), set_config('app.usuario_id', %s, true), "
        "set_config('app.vendedor_id', %s, true)",
        (usuario.rol, str(usuario.id), vendedor),
    )


@contextmanager
def transaccion_usuario(
    conn: psycopg.Connection, usuario: Usuario, *, solo_lectura: bool = True
) -> Iterator[psycopg.Connection]:
    """Transacción propia con la identidad declarada; muere con la transacción."""
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("se requiere una conexión sin transacción abierta")
    with conn.transaction():
        if solo_lectura:
            conn.execute("SET TRANSACTION READ ONLY")
        declarar_identidad(conn, usuario)
        yield conn
