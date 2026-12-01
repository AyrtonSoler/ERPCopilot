"""Ejecuta una consulta estructurada con la identidad del usuario.

Compila (permisos y SQL), declara la identidad para RLS y ejecuta en una
transacción de solo lectura. El resultado ya viene filtrado por rol y es lo
único que verá el LLM.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import psycopg

from backend.db.sesion import declarar_identidad
from backend.policy.access import Nivel, Usuario
from backend.semantic.compiler import compilar
from backend.semantic.models import ConsultaEstructurada, ResultadoConsulta

# Mensaje idéntico para "no existe" y "existe pero no es tuyo": no confirma
# la existencia de registros fuera del alcance del usuario.
SIN_RESULTADOS_ALCANCE = "No encontré resultados dentro de tu alcance ({alcance})."


def _valor(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def fecha_corte(conn: psycopg.Connection) -> date:
    return conn.execute("SELECT erp.fecha_corte()").fetchone()[0]


def ejecutar_consulta(
    conn: psycopg.Connection, consulta: ConsultaEstructurada, usuario: Usuario
) -> ResultadoConsulta:
    """Compila y ejecuta. Propaga PermisoDenegado y ConsultaInvalida.

    Todo ocurre en una transacción propia y de solo lectura: la identidad
    declarada para RLS muere con ella. Por eso la conexión debe llegar sin
    transacción abierta.
    """
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("ejecutar_consulta requiere una conexión sin transacción abierta")
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        corte = fecha_corte(conn)
        comp = compilar(consulta, usuario, corte)
        declarar_identidad(conn, usuario)
        cur = conn.execute(comp.sql, comp.parametros)
        nombres = [c.name for c in cur.description]
        filas = [dict(zip(nombres, map(_valor, f), strict=True)) for f in cur.fetchall()]
    # Una fila sin ninguna métrica (p. ej. el agregado vacío) no es un dato.
    metricas = [c.nombre for c in comp.columnas if c.tipo == "metrica"]
    filas = [f for f in filas if any(f[m] is not None for m in metricas)]
    truncado = len(filas) > comp.limite
    advertencias = list(comp.advertencias)
    if not filas and Nivel.ALCANCE in comp.niveles.values():
        advertencias.append(SIN_RESULTADOS_ALCANCE.format(alcance=comp.alcance_aplicado))
    return ResultadoConsulta(
        columnas=comp.columnas,
        filas=filas[: comp.limite],
        periodo=comp.periodo,
        fecha_corte=corte,
        alcance_aplicado=comp.alcance_aplicado,
        advertencias=advertencias,
        sql=comp.sql,
        parametros=[_valor(p) for p in comp.parametros],
        truncado=truncado,
    )
