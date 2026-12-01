"""Herramientas de lectura del paquete Operaciones: existencias y CEDIS."""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Nivel
from backend.policy.alcance import condicion_alcance
from backend.tools.base import Contexto, NoEncontrado, herramienta
from backend.tools.conversion import fila_dict
from backend.tools.entidades import resolver_cedis, resolver_producto


class Existencia(BaseModel):
    sku: str
    producto: str
    cedis: str
    toneladas: float
    demanda_30d_t: float = Field(description="Toneladas pedidas en los últimos 30 días.")
    dias_cobertura: float | None = Field(description="Existencias / demanda diaria (30 días).")


class Existencias(BaseModel):
    fecha_corte: str
    alcance_aplicado: str | None = None
    filas: list[Existencia]


@herramienta("ver_existencias", area="operaciones")
def ver_existencias(
    ctx: Contexto, producto: str | None = None, cedis: str | None = None
) -> Existencias:
    """Existencias por producto y CEDIS a la fecha de corte, con demanda de 30 días
    y días de cobertura. Ambos filtros son opcionales y toleran errores de escritura."""
    condiciones, params, alcance = [], [], None
    with transaccion_usuario(ctx.conn, ctx.usuario):
        if producto:
            pid, _, _ = resolver_producto(ctx, producto)
            condiciones.append("e.producto_id = %s")
            params.append(pid)
        if cedis:
            kid, _, _ = resolver_cedis(ctx, cedis)
            condiciones.append("e.cedis_id = %s")
            params.append(kid)
        if ctx.acceso("operaciones").nivel is Nivel.ALCANCE:
            cond, p, alcance = condicion_alcance(
                {"cedis": "e.cedis_id"}, ctx.usuario, ctx.politicas, "ver_existencias"
            )
            condiciones.append(cond)
            params += p
        where = (" WHERE " + " AND ".join(condiciones)) if condiciones else ""
        filas = ctx.conn.execute(
            f"""WITH d AS (
                    SELECT pl.producto_id, p.cedis_id, sum(pl.toneladas) AS demanda
                      FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id
                     WHERE p.estatus <> 'cancelado' AND p.fecha > erp.fecha_corte() - 30
                     GROUP BY 1, 2)
                SELECT pr.sku, pr.nombre, cd.nombre, e.toneladas, coalesce(d.demanda, 0),
                       round(e.toneladas / nullif(d.demanda / 30.0, 0), 1)
                  FROM erp.existencias e
                  JOIN erp.productos pr ON pr.id = e.producto_id
                  JOIN erp.cedis cd ON cd.id = e.cedis_id
                  LEFT JOIN d ON d.producto_id = e.producto_id AND d.cedis_id = e.cedis_id
                {where}
                 ORDER BY pr.sku, cd.clave LIMIT 200""",
            params,
        ).fetchall()
        corte = ctx.conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
    if not filas:
        raise NoEncontrado("No encontré existencias con esos filtros dentro de tu alcance.")
    cols = ["sku", "producto", "cedis", "toneladas", "demanda_30d_t", "dias_cobertura"]
    return Existencias(
        fecha_corte=corte.isoformat(),
        alcance_aplicado=alcance,
        filas=[Existencia(**fila_dict(cols, f)) for f in filas],
    )


class Cedis(BaseModel):
    clave: str
    nombre: str
    estado: str


@herramienta("buscar_cedis", area="operaciones")
def buscar_cedis(ctx: Contexto, texto: str | None = None) -> list[Cedis]:
    """Lista los centros de distribución (CEDIS), o el que coincida con el texto."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        if texto:
            kid, _, _ = resolver_cedis(ctx, texto)
            filas = ctx.conn.execute(
                "SELECT clave, nombre, estado FROM erp.cedis WHERE id = %s", (kid,)
            ).fetchall()
        else:
            filas = ctx.conn.execute(
                "SELECT clave, nombre, estado FROM erp.cedis ORDER BY clave"
            ).fetchall()
    return [Cedis(clave=c, nombre=n, estado=e) for c, n, e in filas]
