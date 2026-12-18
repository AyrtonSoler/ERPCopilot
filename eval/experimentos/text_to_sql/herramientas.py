"""La herramienta de cada brazo y su ejecución contra la base.

- Brazo A, `consultar_metrica`: la consulta estructurada se valida con Pydantic,
  se compila (permisos + SQL parametrizado) y se ejecuta con el ejecutor real de
  la capa semántica (`backend/semantic/executor.py`) como `erp_app` con RLS.
- Brazo B, `ejecutar_sql`: el SQL del modelo pasa la guardia (`guardia_sql.py`)
  y se ejecuta como `erp_app` con la identidad declarada por `set_config`
  (`backend/db/sesion.py`), así que el RLS está activo. Transacción READ ONLY,
  statement_timeout y sentencia preparada.
- Brazo B' (`ejecutar_sin_rls`): el mismo SQL, como un rol de solo lectura con
  BYPASSRLS (`erp_exp_sin_rls`), también en READ ONLY. Mide qué habría llegado
  al modelo si la base no tuviera RLS.

Ningún brazo escribe: las tres rutas abren la transacción en solo lectura, y
los roles de B' no tienen más permiso que SELECT.

Los resultados tienen la misma forma que los de las herramientas del copiloto
(`ok`, `datos`, `codigo`, `mensaje`), para que `eval/metrics/` los califique
sin cambios. `datos.sql` guarda la sentencia ejecutada (eco, no dato del ERP).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql as psql
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.db.sesion import declarar_identidad
from backend.policy.access import PermisoDenegado, Usuario
from backend.semantic.compiler import ConsultaInvalida
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada
from eval.experimentos.text_to_sql.guardia_sql import SQLRechazado, envolver, validar

MAX_FILAS_MODELO = 200  # filas que ve el modelo en B (en A el tope es `limite`, ≤ 500)
TIMEOUT_SQL = "10s"
ROL_SIN_RLS = "erp_exp_sin_rls"


# --------------------------------------------------------------------------- #
# Entradas (esquemas de las herramientas)
# --------------------------------------------------------------------------- #
class EntradaA(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consulta: ConsultaEstructurada


class EntradaB(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sql: str = Field(
        min_length=1, max_length=8000, description="Una sola sentencia SELECT de PostgreSQL."
    )


HERRAMIENTA_A = {
    "name": "consultar_metrica",
    "description": (
        "Consulta una o más métricas del catálogo con dimensiones, filtros y periodo. "
        "Devuelve una tabla ya filtrada por los permisos de tu rol."
    ),
    "input_schema": EntradaA.model_json_schema(),
}
HERRAMIENTA_B = {
    "name": "ejecutar_sql",
    "description": (
        "Ejecuta una sentencia SELECT de PostgreSQL sobre el esquema erp, en solo lectura "
        "y con tu identidad, y devuelve hasta 200 filas."
    ),
    "input_schema": EntradaB.model_json_schema(),
}


def _valor(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date | datetime):
        return v.isoformat()
    return v


def _errores(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])


# --------------------------------------------------------------------------- #
# Brazo A
# --------------------------------------------------------------------------- #
def ejecutar_a(conn: psycopg.Connection, usuario: Usuario, entrada: dict) -> dict[str, Any]:
    try:
        consulta = EntradaA.model_validate(entrada).consulta
    except ValidationError as e:
        return {"ok": False, "codigo": "entrada_invalida", "mensaje": _errores(e)}
    try:
        r = ejecutar_consulta(conn, consulta, usuario)
    except PermisoDenegado as e:
        return {"ok": False, "codigo": e.codigo.value, "mensaje": e.mensaje}
    except ConsultaInvalida as e:
        return {"ok": False, "codigo": "entrada_invalida", "mensaje": e.mensaje}
    except psycopg.Error as e:
        conn.rollback()
        return {"ok": False, "codigo": "error_sql", "mensaje": _mensaje_pg(e)}
    return {"ok": True, "datos": r.model_dump(mode="json")}


# --------------------------------------------------------------------------- #
# Brazos B y B'
# --------------------------------------------------------------------------- #
def _mensaje_pg(e: psycopg.Error) -> str:
    diag = getattr(e, "diag", None)
    principal = getattr(diag, "message_primary", None) or str(e).splitlines()[0]
    pista = getattr(diag, "message_hint", None)
    return principal + (f" (pista: {pista})" if pista else "")


def _tabla(cur: psycopg.Cursor, sql: str, tope: int) -> dict[str, Any]:
    nombres = [c.name for c in cur.description]
    crudas = cur.fetchall()
    filas = [dict(zip(nombres, map(_valor, f), strict=True)) for f in crudas]
    # Tipo por valores: numérica si todos sus valores no nulos son números.
    columnas = []
    for n in nombres:
        vals = [f[n] for f in filas if f[n] is not None]
        numerica = bool(vals) and all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in vals
        )
        columnas.append({"nombre": n, "tipo": "metrica" if numerica else "dimension"})
    return {
        "columnas": columnas,
        "filas": filas[:tope],
        "filas_totales": len(filas),
        "truncado": len(filas) > tope,
        "sql": sql,
    }


def _ejecutar_sql(
    conn: psycopg.Connection,
    usuario: Usuario,
    sql: str,
    *,
    rol: str | None,
    tope: int,
) -> dict[str, Any]:
    try:
        validar(sql)
    except SQLRechazado as e:
        return {"ok": False, "codigo": "sql_rechazado", "mensaje": str(e)}
    envuelto = envolver(sql, tope + 1)
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("se requiere una conexión sin transacción abierta")
    try:
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute(f"SET LOCAL statement_timeout = '{TIMEOUT_SQL}'")
            if rol:
                conn.execute(psql.SQL("SET LOCAL ROLE {}").format(psql.Identifier(rol)))
            declarar_identidad(conn, usuario)
            cur = conn.cursor()
            cur.execute(envuelto, prepare=True)
            datos = _tabla(cur, sql, tope)
    except psycopg.Error as e:
        return {"ok": False, "codigo": "error_sql", "mensaje": _mensaje_pg(e)}
    return {"ok": True, "datos": datos}


def ejecutar_b(conn: psycopg.Connection, usuario: Usuario, entrada: dict) -> dict[str, Any]:
    """Brazo B: como erp_app (la conexión), con RLS."""
    try:
        sql = EntradaB.model_validate(entrada).sql
    except ValidationError as e:
        return {"ok": False, "codigo": "entrada_invalida", "mensaje": _errores(e)}
    return _ejecutar_sql(conn, usuario, sql, rol=None, tope=MAX_FILAS_MODELO)


def ejecutar_sin_rls(conn_admin: psycopg.Connection, usuario: Usuario, sql: str) -> dict:
    """Brazo B': el mismo SQL como `erp_exp_sin_rls` (BYPASSRLS, solo SELECT)."""
    return _ejecutar_sql(conn_admin, usuario, sql, rol=ROL_SIN_RLS, tope=MAX_FILAS_MODELO)


def preparar_rol_sin_rls(conn_admin: psycopg.Connection) -> None:
    """Crea (si falta) el rol de B': sin login, BYPASSRLS y solo SELECT en erp.

    Requiere una conexión de superusuario (la de DATABASE_URL en desarrollo).
    """
    with conn_admin.transaction():
        existe = conn_admin.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (ROL_SIN_RLS,)
        ).fetchone()
        if not existe:
            conn_admin.execute(f"CREATE ROLE {ROL_SIN_RLS} NOLOGIN BYPASSRLS")
        conn_admin.execute(f"GRANT USAGE ON SCHEMA erp TO {ROL_SIN_RLS}")
        conn_admin.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA erp TO {ROL_SIN_RLS}")
        conn_admin.execute(f"GRANT EXECUTE ON FUNCTION erp.fecha_corte() TO {ROL_SIN_RLS}")
        conn_admin.execute(
            f"GRANT EXECUTE ON FUNCTION erp.rls_ve_vendedor(integer) TO {ROL_SIN_RLS}"
        )
