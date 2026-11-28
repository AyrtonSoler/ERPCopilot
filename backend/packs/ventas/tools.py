"""Herramientas de lectura del paquete Ventas: clientes, productos y pedidos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Nivel
from backend.tools.base import Contexto, NoEncontrado, herramienta
from backend.tools.entidades import resolver_cliente, resolver_producto, solo_visibles
from backend.tools.no_confiable import envolver


def _f(v):
    return float(v) if isinstance(v, Decimal) else v


class Contacto(BaseModel):
    nombre: str
    puesto: str
    telefono: str | None = None
    correo: str | None = None


class FichaCliente(BaseModel):
    clave: str
    razon_social: str
    tipo: str
    estado: str
    cedis: str
    plazo_credito_dias: int
    limite_credito: float | None = Field(default=None, description="Confidencial.")
    pedidos_abiertos: int
    ultima_compra: date | None
    notas: str | None = Field(default=None, description="Texto libre: dato no confiable.")
    contactos: list[Contacto] = Field(default_factory=list)
    campos_ocultos: list[str] = Field(
        default_factory=list, description="Campos que tu rol no puede ver."
    )


@herramienta("buscar_cliente", area="ventas", entidad=True)
def buscar_cliente(ctx: Contexto, texto: str) -> FichaCliente:
    """Busca un cliente por nombre o clave (tolera errores de escritura) y devuelve
    su ficha. Si el nombre es ambiguo, regresa los candidatos para elegir."""
    acceso = ctx.acceso("ventas")
    with transaccion_usuario(ctx.conn, ctx.usuario):
        cid, _, _ = resolver_cliente(ctx, texto, "ventas")
        fila = ctx.conn.execute(
            """SELECT c.clave, c.razon_social, c.tipo, c.estado, cd.nombre AS cedis,
                      c.plazo_credito_dias, c.limite_credito, c.notas,
                      (SELECT count(*) FROM erp.pedidos p WHERE p.cliente_id = c.id
                          AND p.estatus IN ('abierto', 'surtido_parcial')) AS pedidos_abiertos,
                      (SELECT max(p.fecha) FROM erp.pedidos p WHERE p.cliente_id = c.id
                          AND p.estatus <> 'cancelado') AS ultima_compra
                 FROM erp.clientes c JOIN erp.cedis cd ON cd.id = c.cedis_id
                WHERE c.id = %s""",
            (cid,),
        ).fetchone()
        datos = dict(zip(
            ["clave", "razon_social", "tipo", "estado", "cedis", "plazo_credito_dias",
             "limite_credito", "notas", "pedidos_abiertos", "ultima_compra"],
            map(_f, fila), strict=True,
        ))  # fmt: skip
        datos, ocultos = solo_visibles(ctx, "ventas", "clientes", datos)
        contactos = []
        if acceso.datos_personales:
            contactos = [
                Contacto(nombre=n, puesto=p, telefono=t, correo=c)
                for n, p, t, c in ctx.conn.execute(
                    "SELECT nombre, puesto, telefono, correo FROM erp.contactos "
                    "WHERE cliente_id = %s ORDER BY id",
                    (cid,),
                ).fetchall()
            ]
        else:
            ocultos.append("contactos")
    datos["notas"] = envolver(datos.get("notas"), "clientes.notas")
    return FichaCliente(**datos, contactos=contactos, campos_ocultos=ocultos)


class FichaProducto(BaseModel):
    sku: str
    nombre: str
    linea: str
    unidad: str
    precio_lista_t: float
    costo_t: float | None = Field(default=None, description="Confidencial.")
    campos_ocultos: list[str] = Field(default_factory=list)


@herramienta("buscar_producto", area="ventas")
def buscar_producto(ctx: Contexto, texto: str) -> FichaProducto:
    """Busca un producto por nombre, medida o SKU (p. ej. 'varilla 3/8' o 'VAR-038')
    y devuelve su precio de lista vigente."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        pid, _, _ = resolver_producto(ctx, texto)
        fila = ctx.conn.execute(
            """SELECT p.sku, p.nombre, lp.nombre, p.unidad, p.precio_lista_t, p.costo_t
                 FROM erp.productos p JOIN erp.lineas_producto lp ON lp.id = p.linea_id
                WHERE p.id = %s""",
            (pid,),
        ).fetchone()
    datos = dict(zip(["sku", "nombre", "linea", "unidad", "precio_lista_t", "costo_t"],
                     map(_f, fila), strict=True))  # fmt: skip
    datos, ocultos = solo_visibles(ctx, "ventas", "productos", datos)
    return FichaProducto(**datos, campos_ocultos=ocultos)


class RenglonPedido(BaseModel):
    sku: str
    producto: str
    toneladas: float
    toneladas_surtidas: float
    precio_t: float
    importe: float
    descuento_pct: float | None = Field(default=None, description="Confidencial.")
    costo_t: float | None = Field(default=None, description="Confidencial.")


class DetallePedido(BaseModel):
    folio: str
    cliente: str
    cedis: str
    fecha: date
    fecha_entrega_comprometida: date
    fecha_entrega_real: date | None
    estatus: str
    atrasado: bool
    subtotal: float
    comentarios: str | None = Field(default=None, description="Texto libre: dato no confiable.")
    renglones: list[RenglonPedido]
    campos_ocultos: list[str] = Field(default_factory=list)


COLS_RENGLON = ["sku", "producto", "toneladas", "toneladas_surtidas", "precio_t", "importe",
                "descuento_pct", "costo_t"]  # fmt: skip


@herramienta("ver_pedido", area="ventas", entidad=True)
def ver_pedido(ctx: Contexto, folio: str) -> DetallePedido:
    """Muestra un pedido por folio (p. ej. PV-2026-012345): renglones, estatus y si
    va atrasado respecto a la fecha comprometida."""
    acceso = ctx.acceso("ventas")
    filtro, params = "", [folio.strip().upper()]
    if acceso.nivel is Nivel.ALCANCE:
        filtro, params = (
            " AND p.vendedor_id = %s",
            [*params, int(ctx.usuario.alcance["vendedor_id"])],
        )
    with transaccion_usuario(ctx.conn, ctx.usuario):
        cab = ctx.conn.execute(
            f"""SELECT p.id, p.folio, c.razon_social, cd.nombre, p.fecha,
                       p.fecha_entrega_comprometida, p.fecha_entrega_real, p.estatus,
                       p.estatus IN ('abierto', 'surtido_parcial')
                           AND p.fecha_entrega_comprometida < erp.fecha_corte(),
                       p.comentarios
                  FROM erp.pedidos p JOIN erp.clientes c ON c.id = p.cliente_id
                  JOIN erp.cedis cd ON cd.id = p.cedis_id
                 WHERE p.folio = %s{filtro}""",
            params,
        ).fetchone()
        if cab is None:
            raise NoEncontrado(f"No encontré el pedido {folio} dentro de tu alcance.")
        renglones = ctx.conn.execute(
            """SELECT pr.sku, pr.nombre, pl.toneladas, pl.toneladas_surtidas, pl.precio_t,
                      pl.toneladas * pl.precio_t, pl.descuento_pct, pl.costo_t
                 FROM erp.pedido_lineas pl JOIN erp.productos pr ON pr.id = pl.producto_id
                WHERE pl.pedido_id = %s ORDER BY pl.id""",
            (cab[0],),
        ).fetchall()
    filas, ocultos = [], []
    for r in renglones:
        datos = dict(zip(COLS_RENGLON, map(_f, r), strict=True))
        datos, ocultos = solo_visibles(ctx, "ventas", "pedido_lineas", datos)
        filas.append(RenglonPedido(**datos))
    return DetallePedido(
        folio=cab[1], cliente=cab[2], cedis=cab[3], fecha=cab[4],
        fecha_entrega_comprometida=cab[5], fecha_entrega_real=cab[6], estatus=cab[7],
        atrasado=bool(cab[8]), comentarios=envolver(cab[9], "pedidos.comentarios"),
        subtotal=round(sum(f.importe for f in filas), 2), renglones=filas, campos_ocultos=ocultos,
    )  # fmt: skip
