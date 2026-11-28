"""Herramientas de lectura del paquete Compras: proveedores y órdenes de compra."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.tools.base import Contexto, NoEncontrado, herramienta
from backend.tools.conversion import fila_dict
from backend.tools.entidades import resolver_proveedor, solo_visibles
from backend.tools.no_confiable import envolver


class FichaProveedor(BaseModel):
    clave: str
    razon_social: str
    categoria: str
    contacto_nombre: str | None = Field(default=None, description="Restringido.")
    contacto_telefono: str | None = Field(default=None, description="Restringido.")
    contacto_correo: str | None = Field(default=None, description="Restringido.")
    rfc: str | None = Field(default=None, description="Restringido.")
    notas: str | None = Field(default=None, description="Texto libre: dato no confiable.")
    ordenes_abiertas: int
    gasto_12_meses: float | None = Field(default=None, description="Confidencial.")
    campos_ocultos: list[str] = Field(default_factory=list)


@herramienta("buscar_proveedor", area="compras", entidad=True)
def buscar_proveedor(ctx: Contexto, texto: str) -> FichaProveedor:
    """Busca un proveedor por nombre o clave y devuelve su ficha."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        pid, _, _ = resolver_proveedor(ctx, texto)
        f = ctx.conn.execute(
            """SELECT pv.clave, pv.razon_social, pv.categoria, pv.contacto_nombre,
                      pv.contacto_telefono, pv.contacto_correo, pv.rfc, pv.notas,
                      (SELECT count(*) FROM erp.ordenes_compra oc WHERE oc.proveedor_id = pv.id
                          AND oc.estatus IN ('abierta', 'parcial')),
                      (SELECT coalesce(sum(oc.total), 0) FROM erp.ordenes_compra oc
                        WHERE oc.proveedor_id = pv.id AND oc.estatus <> 'cancelada'
                          AND oc.fecha > erp.fecha_corte() - 365)
                 FROM erp.proveedores pv WHERE pv.id = %s""",
            (pid,),
        ).fetchone()
    cols = ["clave", "razon_social", "categoria", "contacto_nombre", "contacto_telefono",
            "contacto_correo", "rfc", "notas", "ordenes_abiertas", "gasto_12_meses"]  # fmt: skip
    datos, ocultos = solo_visibles(ctx, "compras", "proveedores", fila_dict(cols, f))
    # El gasto se calcula de ordenes_compra.total, que es confidencial.
    gasto, _ = solo_visibles(ctx, "compras", "ordenes_compra", {"total": datos["gasto_12_meses"]})
    if "total" not in gasto:
        datos.pop("gasto_12_meses")
        ocultos.append("gasto_12_meses")
    datos["notas"] = envolver(datos.get("notas"), "proveedores.notas")
    return FichaProveedor(**datos, campos_ocultos=ocultos)


class OrdenCompra(BaseModel):
    folio: str
    proveedor: str
    planta: str
    categoria: str
    descripcion: str
    fecha: date
    fecha_entrega_estimada: date
    fecha_recepcion: date | None
    cantidad: float
    unidad: str
    estatus: str
    precio_unitario: float | None = Field(default=None, description="Confidencial.")
    total: float | None = Field(default=None, description="Confidencial.")
    campos_ocultos: list[str] = Field(default_factory=list)


@herramienta("ver_orden_compra", area="compras", entidad=True)
def ver_orden_compra(ctx: Contexto, folio: str) -> OrdenCompra:
    """Muestra una orden de compra por folio (p. ej. OC-2026-00123)."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        f = ctx.conn.execute(
            """SELECT oc.folio, pv.razon_social, pl.nombre, oc.categoria, oc.descripcion,
                      oc.fecha, oc.fecha_entrega_estimada, oc.fecha_recepcion, oc.cantidad,
                      oc.unidad, oc.estatus, oc.precio_unitario, oc.total
                 FROM erp.ordenes_compra oc JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
                 JOIN erp.plantas pl ON pl.id = oc.planta_id
                WHERE oc.folio = %s""",
            (folio.strip().upper(),),
        ).fetchone()
    if f is None:
        raise NoEncontrado(f"No encontré la orden de compra {folio} dentro de tu alcance.")
    cols = ["folio", "proveedor", "planta", "categoria", "descripcion", "fecha",
            "fecha_entrega_estimada", "fecha_recepcion", "cantidad", "unidad", "estatus",
            "precio_unitario", "total"]  # fmt: skip
    datos, ocultos = solo_visibles(ctx, "compras", "ordenes_compra", fila_dict(cols, f))
    return OrdenCompra(**datos, campos_ocultos=ocultos)
