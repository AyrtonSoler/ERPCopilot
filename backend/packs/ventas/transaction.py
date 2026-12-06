"""Transacción del paquete Ventas: proponer (y, tras la aprobación, crear) un pedido."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import psycopg
from pydantic import BaseModel, Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Politicas, Usuario
from backend.tools.base import Contexto, NoEncontrado, TipoHerramienta, herramienta
from backend.tools.entidades import resolver_cliente, resolver_producto
from backend.tools.transacciones import (
    PropuestaTransaccion,
    Validacion,
    candado,
    ejecutor,
    registrar_propuesta,
)

MAX_TONELADAS_RENGLON = 500
IVA = 0.16
# Entrega comprometida por omisión: una semana después de la fecha del pedido
# (el generador usa de 3 a 10 días).
DIAS_ENTREGA = 7


class RenglonSolicitado(BaseModel):
    producto: str = Field(description="Nombre, medida o SKU del producto.")
    toneladas: float = Field(gt=0)


def _fecha(v: Any) -> date | None:
    """El payload pasa por jsonb: las fechas regresan como texto ISO."""
    return date.fromisoformat(v) if isinstance(v, str) else v


def validar_pedido(
    conn: psycopg.Connection, usuario: Usuario, pol: Politicas, payload: dict[str, Any]
) -> list[Validacion]:
    """Reglas del pedido. Corren al proponer y otra vez al aprobar, con los datos
    de ese momento (otro pedido pudo consumir la existencia o el crédito)."""
    cid, cedis_id = payload["cliente_id"], payload["cedis_id"]
    candado(conn, "cliente", cid)
    fila = conn.execute(
        """SELECT c.limite_credito, cd.nombre, erp.fecha_corte()
             FROM erp.clientes c JOIN erp.cedis cd ON cd.id = %s WHERE c.id = %s""",
        (cedis_id, cid),
    ).fetchone()
    if fila is None:  # RLS: el cliente ya no está en el alcance del usuario
        raise NoEncontrado("No encontré ese cliente dentro de tu alcance.")
    limite, cedis, corte = fila
    validaciones = []
    for r in payload["renglones"]:
        sku, toneladas = r["sku"], float(r["toneladas"])
        candado(conn, "existencia", r["producto_id"], cedis_id)
        existencia = conn.execute(
            "SELECT coalesce((SELECT toneladas FROM erp.existencias "
            "WHERE producto_id = %s AND cedis_id = %s), 0)",
            (r["producto_id"], cedis_id),
        ).fetchone()[0]
        validaciones.append(Validacion(
            regla=f"toneladas_en_rango:{sku}",
            ok=0 < toneladas <= MAX_TONELADAS_RENGLON,
            detalle=f"{toneladas} t de {sku} (máximo {MAX_TONELADAS_RENGLON} t por renglón)",
        ))  # fmt: skip
        validaciones.append(Validacion(
            regla=f"existencia_suficiente:{sku}",
            ok=float(existencia) >= toneladas,
            detalle=f"{float(existencia):.1f} t disponibles de {sku} en {cedis}",
        ))  # fmt: skip
    saldo, vencido = conn.execute(
        """SELECT coalesce(sum(saldo) FILTER (WHERE saldo > 0.005), 0),
                  coalesce(sum(saldo) FILTER (WHERE vencida), 0)
             FROM erp.cartera WHERE cliente_id = %s""",
        (cid,),
    ).fetchone()
    validaciones.append(Validacion(
        regla="sin_cartera_vencida",
        ok=float(vencido) <= 0.005,
        detalle="El cliente no tiene saldo vencido" if float(vencido) <= 0.005
        else "El cliente tiene saldo vencido; la política de crédito retiene pedidos nuevos",
    ))  # fmt: skip
    total = float(payload["total"])
    ve_credito = pol.exigir_acceso(usuario, "ventas").nivel.ve_confidencial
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
    entrega = _fecha(payload.get("fecha_entrega"))
    if entrega is not None:
        validaciones.append(Validacion(
            regla="fecha_entrega_futura", ok=entrega > corte,
            detalle=f"Entrega solicitada {entrega} (fecha de corte {corte})",
        ))  # fmt: skip
    return validaciones


@ejecutor("crear_pedido", area="ventas", validar=validar_pedido)
def ejecutar_pedido(
    conn: psycopg.Connection, usuario: Usuario, payload: dict[str, Any], transaccion_id: str
) -> dict[str, Any]:
    """Crea el pedido (estatus `abierto`) con los precios y descuentos que el
    código calculó al proponerlo. El vendedor es el del cliente; con alcance P,
    RLS rechaza el alta si el cliente no es de su cartera."""
    corte = conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
    vendedor_id = conn.execute(
        "SELECT vendedor_id FROM erp.clientes WHERE id = %s", (payload["cliente_id"],)
    ).fetchone()[0]
    folio = conn.execute("SELECT erp.siguiente_folio_pedido(%s)", (corte,)).fetchone()[0]
    entrega = _fecha(payload.get("fecha_entrega")) or corte + timedelta(days=DIAS_ENTREGA)
    pedido_id = conn.execute(
        """INSERT INTO erp.pedidos (folio, cliente_id, vendedor_id, cedis_id, fecha,
                                    fecha_entrega_comprometida, estatus, comentarios)
           VALUES (%s, %s, %s, %s, %s, %s, 'abierto', %s) RETURNING id""",
        (folio, payload["cliente_id"], vendedor_id, payload["cedis_id"], corte, entrega,
         payload.get("comentarios")),
    ).fetchone()[0]  # fmt: skip
    for r in payload["renglones"]:
        conn.execute(
            """INSERT INTO erp.pedido_lineas
                   (pedido_id, producto_id, toneladas, precio_t, descuento_pct, costo_t)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (pedido_id, r["producto_id"], r["toneladas"], r["precio_t"], r["descuento_pct"],
             r["costo_t"]),
        )  # fmt: skip
    return {
        "folio": folio,
        "pedido_id": pedido_id,
        "cliente": payload["cliente"],
        "fecha": corte,
        "fecha_entrega_comprometida": entrega,
        "total": payload["total"],
    }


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
        cedis_id, cedis = ctx.conn.execute(
            """SELECT c.cedis_id, cd.nombre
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
        lineas = []
        for r in renglones:
            pid, pnombre, sku = resolver_producto(ctx, r.producto)
            lista, costo = ctx.conn.execute(
                "SELECT precio_lista_t, costo_t FROM erp.productos WHERE id = %s", (pid,)
            ).fetchone()
            precio = round(float(lista) * (1 - descuento), 2)
            lineas.append({"producto_id": pid, "sku": sku, "producto": pnombre,
                           "toneladas": round(r.toneladas, 3), "precio_t": precio,
                           "descuento_pct": descuento, "costo_t": float(costo),
                           "importe": round(r.toneladas * precio, 2)})  # fmt: skip
        subtotal = round(sum(linea["importe"] for linea in lineas), 2)
        total = round(subtotal * (1 + IVA), 2)
        payload = {"cliente_id": cid, "cliente": nombre, "cedis_id": cedis_id,
                   "fecha_entrega": fecha_entrega, "comentarios": comentarios,
                   "renglones": lineas, "subtotal": subtotal, "total": total}  # fmt: skip
        validaciones = validar_pedido(ctx.conn, ctx.usuario, ctx.politicas, payload)
        detalle = {
            "cliente": nombre, "cedis": cedis, "fecha_entrega": fecha_entrega,
            "renglones": [{k: v for k, v in linea.items()
                           if k in ("sku", "producto", "toneladas", "precio_t", "importe")}
                          for linea in lineas],
            "subtotal": subtotal, "iva": round(total - subtotal, 2), "total": total,
        }  # fmt: skip
        return registrar_propuesta(
            ctx, "crear_pedido", payload=payload, detalle=detalle, validaciones=validaciones,
            resumen=(
                f"Pedido para {nombre}: {len(lineas)} "
                f"{'renglón' if len(lineas) == 1 else 'renglones'}, {total:,.2f} MXN con IVA"
            ),
        )  # fmt: skip
