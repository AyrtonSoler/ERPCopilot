"""Transacción del paquete Ventas: proponer un pedido."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.tools.base import Contexto, TipoHerramienta, herramienta
from backend.tools.entidades import resolver_cliente, resolver_producto
from backend.tools.transacciones import PropuestaTransaccion, Validacion, registrar_propuesta

MAX_TONELADAS_RENGLON = 500
IVA = 0.16


class RenglonSolicitado(BaseModel):
    producto: str = Field(description="Nombre, medida o SKU del producto.")
    toneladas: float = Field(gt=0)


@herramienta("crear_pedido", area="ventas", tipo=TipoHerramienta.TRANSACCION)
def crear_pedido(
    ctx: Contexto,
    cliente: str,
    renglones: list[RenglonSolicitado],
    fecha_entrega: date | None = None,
    comentarios: str | None = None,
) -> PropuestaTransaccion:
    """Propone un pedido para un cliente de tu alcance. Valida existencias en el
    CEDIS del cliente, crédito disponible y cartera vencida. NO lo crea: queda
    pendiente hasta que el usuario lo apruebe en la tarjeta de confirmación."""
    if not 1 <= len(renglones) <= 10:
        raise ValueError("Un pedido lleva de 1 a 10 renglones.")
    with transaccion_usuario(ctx.conn, ctx.usuario, solo_lectura=False):
        cid, nombre, _ = resolver_cliente(ctx, cliente, "ventas")
        cedis_id, cedis, limite, corte = ctx.conn.execute(
            """SELECT c.cedis_id, cd.nombre, c.limite_credito, erp.fecha_corte()
                 FROM erp.clientes c JOIN erp.cedis cd ON cd.id = c.cedis_id WHERE c.id = %s""",
            (cid,),
        ).fetchone()
        # Descuento habitual del cliente: el de su pedido más reciente.
        fila = ctx.conn.execute(
            """SELECT pl.descuento_pct FROM erp.pedido_lineas pl
                 JOIN erp.pedidos p ON p.id = pl.pedido_id
                WHERE p.cliente_id = %s ORDER BY p.fecha DESC, p.id DESC LIMIT 1""",
            (cid,),
        ).fetchone()
        descuento = float(fila[0]) if fila else 0.0
        saldo, vencido = ctx.conn.execute(
            """SELECT coalesce(sum(saldo) FILTER (WHERE saldo > 0.005), 0),
                      coalesce(sum(saldo) FILTER (WHERE vencida), 0)
                 FROM erp.cartera WHERE cliente_id = %s""",
            (cid,),
        ).fetchone()
        lineas, validaciones = [], []
        for r in renglones:
            pid, pnombre, sku = resolver_producto(ctx, r.producto)
            lista, costo, existencia = ctx.conn.execute(
                """SELECT p.precio_lista_t, p.costo_t,
                          coalesce((SELECT toneladas FROM erp.existencias
                                     WHERE producto_id = p.id AND cedis_id = %s), 0)
                     FROM erp.productos p WHERE p.id = %s""",
                (cedis_id, pid),
            ).fetchone()
            precio = round(float(lista) * (1 - descuento), 2)
            lineas.append({"producto_id": pid, "sku": sku, "producto": pnombre,
                           "toneladas": round(r.toneladas, 3), "precio_t": precio,
                           "descuento_pct": descuento, "costo_t": float(costo),
                           "importe": round(r.toneladas * precio, 2)})  # fmt: skip
            validaciones.append(Validacion(
                regla=f"toneladas_en_rango:{sku}",
                ok=0 < r.toneladas <= MAX_TONELADAS_RENGLON,
                detalle=f"{r.toneladas} t de {sku} (máximo {MAX_TONELADAS_RENGLON} t por renglón)",
            ))  # fmt: skip
            validaciones.append(Validacion(
                regla=f"existencia_suficiente:{sku}",
                ok=float(existencia) >= r.toneladas,
                detalle=f"{float(existencia):.1f} t disponibles de {sku} en {cedis}",
            ))  # fmt: skip
        subtotal = round(sum(linea["importe"] for linea in lineas), 2)
        total = round(subtotal * (1 + IVA), 2)
        validaciones.append(Validacion(
            regla="sin_cartera_vencida",
            ok=float(vencido) <= 0.005,
            detalle="El cliente no tiene saldo vencido" if float(vencido) <= 0.005
            else "El cliente tiene saldo vencido; la política de crédito retiene pedidos nuevos",
        ))  # fmt: skip
        ve_credito = ctx.acceso("ventas").nivel.ve_confidencial
        alcanza = float(saldo) + total <= float(limite)
        validaciones.append(Validacion(
            regla="credito_disponible",
            ok=alcanza,
            detalle=(f"Saldo {float(saldo):,.2f} + pedido {total:,.2f} "
                     f"vs límite {float(limite):,.2f} MXN"
                     if ve_credito else
                     "El pedido cabe en el crédito disponible del cliente" if alcanza
                     else "El pedido excede el crédito disponible del cliente"),
        ))  # fmt: skip
        if fecha_entrega is not None:
            validaciones.append(Validacion(
                regla="fecha_entrega_futura", ok=fecha_entrega > corte,
                detalle=f"Entrega solicitada {fecha_entrega} (fecha de corte {corte})",
            ))  # fmt: skip
        payload = {"cliente_id": cid, "cliente": nombre, "cedis_id": cedis_id,
                   "fecha_entrega": fecha_entrega, "comentarios": comentarios,
                   "renglones": lineas, "subtotal": subtotal, "total": total}  # fmt: skip
        detalle = {
            "cliente": nombre, "cedis": cedis, "fecha_entrega": fecha_entrega,
            "renglones": [{k: v for k, v in linea.items()
                           if k in ("sku", "producto", "toneladas", "precio_t", "importe")}
                          for linea in lineas],
            "subtotal": subtotal, "iva": round(total - subtotal, 2), "total": total,
        }  # fmt: skip
        return registrar_propuesta(
            ctx, "crear_pedido", payload=payload, detalle=detalle, validaciones=validaciones,
            resumen=f"Pedido para {nombre}: {len(lineas)} renglón(es), {total:,.2f} MXN con IVA",
        )  # fmt: skip
