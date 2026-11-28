"""Conexión de la aplicación con la identidad del usuario (para RLS).

La aplicación usa el rol de base `erp_app`, sujeto a las políticas de
backend/db/rls.sql. Antes de cada consulta declara, solo para la transacción
en curso, quién pregunta.
"""

from __future__ import annotations

import psycopg

from backend.config import get_settings
from backend.policy.access import Nivel, Usuario, cargar_politicas


def conectar_app(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or get_settings().app_database_url)


def declarar_identidad(conn: psycopg.Connection, usuario: Usuario) -> None:
    """Fija app.rol, app.usuario_id y app.vendedor_id en la transacción actual.

    `app.vendedor_id` solo se fija si el rol tiene alcance P en Ventas; para el
    resto queda vacío y RLS no limita por vendedor (el compilador ya aplicó los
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
