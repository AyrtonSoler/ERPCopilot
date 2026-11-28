"""Herramientas de lectura del paquete Finanzas: cuenta del cliente y facturas."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.tools.base import Contexto, NoEncontrado, herramienta
from backend.tools.conversion import fila_dict
from backend.tools.entidades import resolver_cliente, solo_visibles


class FacturaAbierta(BaseModel):
    folio: str
    fecha: date
    fecha_vencimiento: date
    total: float
    saldo: float
    dias_vencida: int


class CuentaCliente(BaseModel):
    cliente: str
    clave: str
    plazo_credito_dias: int
    limite_credito: float | None = Field(default=None, description="Confidencial.")
    credito_disponible: float | None = Field(default=None, description="Confidencial.")
    saldo_total: float
    saldo_vencido: float
    saldo_por_antiguedad: dict[str, float]
    facturas_abiertas: list[FacturaAbierta] = Field(description="Hasta 20, las más antiguas.")
    fecha_corte: date
    campos_ocultos: list[str] = Field(default_factory=list)


@herramienta("ver_cuenta_cliente", area="finanzas", entidad=True)
def ver_cuenta_cliente(ctx: Contexto, cliente: str) -> CuentaCliente:
    """Estado de cuenta de un cliente a la fecha de corte: saldo, vencido,
    antigüedad y facturas abiertas."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        cid, nombre, clave = resolver_cliente(ctx, cliente, "finanzas")
        plazo, limite = ctx.conn.execute(
            "SELECT plazo_credito_dias, limite_credito FROM erp.clientes WHERE id = %s", (cid,)
        ).fetchone()
        abiertas = ctx.conn.execute(
            """SELECT f.folio, ca.fecha, ca.fecha_vencimiento, ca.total, ca.saldo, ca.dias_vencida
                 FROM erp.cartera ca JOIN erp.facturas f ON f.id = ca.factura_id
                WHERE ca.cliente_id = %s AND ca.saldo > 0.005
                ORDER BY ca.fecha_vencimiento""",
            (cid,),
        ).fetchall()
        corte = ctx.conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
    cols = ["folio", "fecha", "fecha_vencimiento", "total", "saldo", "dias_vencida"]
    facturas = [FacturaAbierta(**fila_dict(cols, f)) for f in abiertas]
    buckets = {"al corriente": 0.0, "1-30 días": 0.0, "31-60 días": 0.0,
               "61-90 días": 0.0, "más de 90 días": 0.0}  # fmt: skip
    for f in facturas:
        d = f.dias_vencida if f.fecha_vencimiento < corte else 0
        clave_b = ("al corriente" if d == 0 else "1-30 días" if d <= 30 else "31-60 días"
                   if d <= 60 else "61-90 días" if d <= 90 else "más de 90 días")  # fmt: skip
        buckets[clave_b] = round(buckets[clave_b] + f.saldo, 2)
    saldo = round(sum(f.saldo for f in facturas), 2)
    datos = {"limite_credito": float(limite), "credito_disponible": round(float(limite) - saldo, 2)}
    visibles, ocultos = solo_visibles(
        ctx, "finanzas", "clientes", {"limite_credito": datos["limite_credito"]}
    )
    if "limite_credito" not in visibles:
        datos, ocultos = {}, ["limite_credito", "credito_disponible"]
    return CuentaCliente(
        cliente=nombre, clave=clave, plazo_credito_dias=plazo, **datos,
        saldo_total=saldo, saldo_vencido=round(saldo - buckets["al corriente"], 2),
        saldo_por_antiguedad=buckets, facturas_abiertas=facturas[:20], fecha_corte=corte,
        campos_ocultos=ocultos,
    )  # fmt: skip


class Pago(BaseModel):
    fecha: date
    monto: float
    metodo: str
    referencia: str


class DetalleFactura(BaseModel):
    folio: str
    cliente: str
    pedido: str
    fecha: date
    fecha_vencimiento: date
    subtotal: float
    iva: float
    total: float
    pagado: float
    saldo: float
    estatus: str
    vencida: bool
    pagos: list[Pago]


@herramienta("ver_factura", area="finanzas", entidad=True)
def ver_factura(ctx: Contexto, folio: str) -> DetalleFactura:
    """Muestra una factura por folio (p. ej. FA-2026-001234) con sus pagos y saldo."""
    with transaccion_usuario(ctx.conn, ctx.usuario):
        f = ctx.conn.execute(
            """SELECT f.id, f.folio, c.razon_social, p.folio, f.fecha, f.fecha_vencimiento,
                      f.subtotal, f.iva, f.total, ca.pagado, ca.saldo, f.estatus, ca.vencida
                 FROM erp.facturas f JOIN erp.clientes c ON c.id = f.cliente_id
                 JOIN erp.pedidos p ON p.id = f.pedido_id
                 JOIN erp.cartera ca ON ca.factura_id = f.id
                WHERE f.folio = %s""",
            (folio.strip().upper(),),
        ).fetchone()
        if f is None:
            raise NoEncontrado(f"No encontré la factura {folio} dentro de tu alcance.")
        pagos = ctx.conn.execute(
            "SELECT fecha, monto, metodo, referencia FROM erp.pagos WHERE factura_id = %s "
            "ORDER BY fecha",
            (f[0],),
        ).fetchall()
    cols = ["folio", "cliente", "pedido", "fecha", "fecha_vencimiento", "subtotal", "iva",
            "total", "pagado", "saldo", "estatus", "vencida"]  # fmt: skip
    return DetalleFactura(
        **fila_dict(cols, f[1:]),
        pagos=[Pago(**fila_dict(["fecha", "monto", "metodo", "referencia"], p)) for p in pagos],
    )
