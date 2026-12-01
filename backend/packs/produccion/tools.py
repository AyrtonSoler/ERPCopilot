"""Herramientas de lectura del paquete Producción: órdenes y líneas."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Nivel
from backend.policy.alcance import condicion_alcance
from backend.tools.base import Contexto, NoEncontrado, herramienta
from backend.tools.conversion import fila_dict
from backend.tools.entidades import resolver_linea_produccion


class OrdenProduccion(BaseModel):
    folio: str
    planta: str
    linea_produccion: str
    sku: str
    producto: str
    semana_inicio: date
    toneladas_plan: float
    toneladas_real: float | None
    cumplimiento: float | None
    estatus: str


def _alcance_planta(ctx: Contexto, columna: str) -> tuple[str, list]:
    if ctx.acceso("produccion").nivel is Nivel.ALCANCE:
        cond, params, _ = condicion_alcance(
            {"plantas": columna}, ctx.usuario, ctx.politicas, "produccion"
        )
        return f" AND {cond}", params
    return "", []


@herramienta("ver_orden_produccion", area="produccion", entidad=True)
def ver_orden_produccion(ctx: Contexto, folio: str) -> OrdenProduccion:
    """Muestra una orden de producción por folio (p. ej. OP-2026-01234)."""
    filtro, params = _alcance_planta(ctx, "op.planta_id")
    with transaccion_usuario(ctx.conn, ctx.usuario):
        f = ctx.conn.execute(
            f"""SELECT op.folio, pl.nombre, lp.nombre, pr.sku, pr.nombre, op.semana_inicio,
                       op.toneladas_plan, op.toneladas_real,
                       round(op.toneladas_real / nullif(op.toneladas_plan, 0), 3), op.estatus
                  FROM erp.ordenes_produccion op
                  JOIN erp.plantas pl ON pl.id = op.planta_id
                  JOIN erp.lineas_produccion lp ON lp.id = op.linea_produccion_id
                  JOIN erp.productos pr ON pr.id = op.producto_id
                 WHERE op.folio = %s{filtro}""",
            [folio.strip().upper(), *params],
        ).fetchone()
    if f is None:
        raise NoEncontrado(f"No encontré la orden {folio} dentro de tu alcance.")
    return OrdenProduccion(**fila_dict(list(OrdenProduccion.model_fields), f))


class SemanaLinea(BaseModel):
    semana_inicio: date
    toneladas_plan: float
    toneladas_real: float
    cumplimiento: float | None
    horas_paro: float


class Paro(BaseModel):
    inicio: datetime
    fin: datetime
    horas: float
    tipo: str
    causa: str


class DetalleLinea(BaseModel):
    clave: str
    nombre: str
    planta: str
    capacidad_t_semana: float
    ultimas_semanas: list[SemanaLinea]
    paros_ultimos_30_dias: list[Paro]


@herramienta("ver_linea", area="produccion")
def ver_linea(ctx: Contexto, linea: str) -> DetalleLinea:
    """Desempeño de una línea de producción: plan contra real de las últimas 8
    semanas y paros de los últimos 30 días."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        lid, _, _ = resolver_linea_produccion(ctx, linea)
        cab = ctx.conn.execute(
            """SELECT lp.clave, lp.nombre, pl.nombre, lp.capacidad_t_semana
                 FROM erp.lineas_produccion lp JOIN erp.plantas pl ON pl.id = lp.planta_id
                WHERE lp.id = %s""",
            (lid,),
        ).fetchone()
        semanas = ctx.conn.execute(
            """WITH s AS (
                   SELECT semana_inicio, sum(toneladas_plan) AS plan,
                          coalesce(sum(toneladas_real), 0) AS real
                     FROM erp.ordenes_produccion
                    WHERE linea_produccion_id = %s AND estatus <> 'programada'
                    GROUP BY 1 ORDER BY 1 DESC LIMIT 8)
               SELECT s.semana_inicio, s.plan, s.real, round(s.real / nullif(s.plan, 0), 3),
                      coalesce((SELECT sum(horas) FROM erp.paros pa
                                 WHERE pa.linea_produccion_id = %s
                                   AND pa.inicio::date BETWEEN s.semana_inicio
                                                           AND s.semana_inicio + 6), 0)
                 FROM s ORDER BY 1""",
            (lid, lid),
        ).fetchall()
        paros = ctx.conn.execute(
            """SELECT inicio, fin, horas, tipo, causa FROM erp.paros
                WHERE linea_produccion_id = %s AND inicio::date > erp.fecha_corte() - 30
                ORDER BY inicio""",
            (lid,),
        ).fetchall()
    cols_s = ["semana_inicio", "toneladas_plan", "toneladas_real", "cumplimiento", "horas_paro"]
    return DetalleLinea(
        **fila_dict(["clave", "nombre", "planta", "capacidad_t_semana"], cab),
        ultimas_semanas=[SemanaLinea(**fila_dict(cols_s, s)) for s in semanas],
        paros_ultimos_30_dias=[
            Paro(**fila_dict(["inicio", "fin", "horas", "tipo", "causa"], p)) for p in paros
        ],
    )
