"""Transacción del paquete Finanzas: proponer (y, tras la aprobación, registrar)
un pago de cliente."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

import psycopg
from pydantic import Field

from backend.db.sesion import transaccion_usuario
from backend.policy.access import Politicas, Usuario
from backend.tools.base import Contexto, NoEncontrado, TipoHerramienta, herramienta
from backend.tools.transacciones import (
    PropuestaTransaccion,
    Validacion,
    candado,
    ejecutor,
    registrar_propuesta,
)


def validar_pago(
    conn: psycopg.Connection, usuario: Usuario, pol: Politicas, payload: dict[str, Any]
) -> list[Validacion]:
    """Reglas del pago, evaluadas al proponer y otra vez al aprobar."""
    fid, monto, referencia = payload["factura_id"], float(payload["monto"]), payload["referencia"]
    fecha = payload["fecha"]
    fecha = date.fromisoformat(fecha) if isinstance(fecha, str) else fecha
    candado(conn, "factura", fid)
    candado(conn, "referencia_pago", referencia)
    fila = conn.execute(
        """SELECT f.folio, f.fecha, ca.saldo, erp.fecha_corte()
             FROM erp.facturas f JOIN erp.cartera ca ON ca.factura_id = f.id WHERE f.id = %s""",
        (fid,),
    ).fetchone()
    if fila is None:
        raise NoEncontrado("No encontré esa factura dentro de tu alcance.")
    folio, fecha_factura, saldo, corte = fila
    repetida = conn.execute(
        "SELECT count(*) FROM erp.pagos WHERE referencia = %s", (referencia,)
    ).fetchone()[0]
    return [
        Validacion(regla="factura_con_saldo", ok=float(saldo) > 0.005,
                   detalle=f"Saldo de {folio}: {float(saldo):,.2f} MXN"),
        Validacion(regla="monto_no_excede_saldo", ok=monto <= float(saldo) + 0.01,
                   detalle=f"Pago {monto:,.2f} vs saldo {float(saldo):,.2f} MXN"),
        Validacion(regla="referencia_unica", ok=repetida == 0,
                   detalle="Referencia nueva" if repetida == 0 else "La referencia ya existe"),
        Validacion(regla="fecha_valida", ok=fecha_factura <= fecha <= corte,
                   detalle=f"Fecha de pago {fecha} (factura {fecha_factura}, corte {corte})"),
    ]  # fmt: skip


@ejecutor("registrar_pago", area="finanzas", validar=validar_pago)
def ejecutar_pago(
    conn: psycopg.Connection, usuario: Usuario, payload: dict[str, Any], transaccion_id: str
) -> dict[str, Any]:
    """Registra el pago y actualiza el estatus de la factura (parcial o pagada)."""
    pago_id = conn.execute(
        """INSERT INTO erp.pagos (factura_id, cliente_id, fecha, monto, metodo, referencia)
           SELECT f.id, f.cliente_id, %s, %s, %s, %s FROM erp.facturas f WHERE f.id = %s
           RETURNING id""",
        (payload["fecha"], payload["monto"], payload["metodo"], payload["referencia"],
         payload["factura_id"]),
    ).fetchone()[0]  # fmt: skip
    saldo = float(
        conn.execute(
            "SELECT saldo FROM erp.cartera WHERE factura_id = %s", (payload["factura_id"],)
        ).fetchone()[0]
    )
    estatus = "pagada" if saldo <= 0.005 else "parcial"
    conn.execute(
        "UPDATE erp.facturas SET estatus = %s WHERE id = %s", (estatus, payload["factura_id"])
    )
    return {
        "pago_id": pago_id,
        "factura": payload["folio"],
        "monto": payload["monto"],
        "saldo_despues": round(saldo, 2),
        "estatus_factura": estatus,
    }


@herramienta("registrar_pago", area="finanzas", tipo=TipoHerramienta.TRANSACCION)
def registrar_pago(
    ctx: Contexto,
    factura: str,
    monto: Annotated[float, Field(gt=0)],
    referencia: Annotated[str, Field(min_length=3, max_length=40)],
    metodo: Literal["transferencia", "cheque"] = "transferencia",
    fecha: date | None = None,
) -> PropuestaTransaccion:
    """Propone registrar un pago contra una factura. Valida que el monto no exceda
    el saldo y que la referencia no esté repetida. NO lo registra: queda
    pendiente de aprobación."""
    with transaccion_usuario(ctx.conn, ctx.usuario, solo_lectura=False):
        f = ctx.conn.execute(
            """SELECT f.id, f.folio, c.razon_social, ca.saldo, erp.fecha_corte()
                 FROM erp.facturas f JOIN erp.clientes c ON c.id = f.cliente_id
                 JOIN erp.cartera ca ON ca.factura_id = f.id WHERE f.folio = %s""",
            (factura.strip().upper(),),
        ).fetchone()
        if f is None:
            raise NoEncontrado(f"No encontré la factura {factura} dentro de tu alcance.")
        fid, folio, cliente, saldo, corte = f
        payload = {"factura_id": fid, "folio": folio, "monto": round(monto, 2), "metodo": metodo,
                   "referencia": referencia, "fecha": fecha or corte}  # fmt: skip
        validaciones = validar_pago(ctx.conn, ctx.usuario, ctx.politicas, payload)
        detalle = {"factura": folio, "cliente": cliente, "monto": round(monto, 2),
                   "metodo": metodo, "referencia": referencia, "fecha": payload["fecha"],
                   "saldo_despues": round(float(saldo) - monto, 2)}  # fmt: skip
        return registrar_propuesta(
            ctx, "registrar_pago", payload=payload, detalle=detalle, validaciones=validaciones,
            resumen=f"Registrar pago de {monto:,.2f} MXN a {folio} ({cliente})",
        )  # fmt: skip
