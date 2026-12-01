"""Transacción del paquete Finanzas: proponer el registro de un pago de cliente."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import Field

from backend.db.sesion import transaccion_usuario
from backend.tools.base import Contexto, NoEncontrado, TipoHerramienta, herramienta
from backend.tools.transacciones import PropuestaTransaccion, Validacion, registrar_propuesta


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
            """SELECT f.id, f.folio, c.razon_social, ca.saldo, f.fecha, erp.fecha_corte()
                 FROM erp.facturas f JOIN erp.clientes c ON c.id = f.cliente_id
                 JOIN erp.cartera ca ON ca.factura_id = f.id WHERE f.folio = %s""",
            (factura.strip().upper(),),
        ).fetchone()
        if f is None:
            raise NoEncontrado(f"No encontré la factura {factura} dentro de tu alcance.")
        fid, folio, cliente, saldo, fecha_factura, corte = f
        fecha = fecha or corte
        repetida = ctx.conn.execute(
            "SELECT count(*) FROM erp.pagos WHERE referencia = %s", (referencia,)
        ).fetchone()[0]
        validaciones = [
            Validacion(regla="factura_con_saldo", ok=float(saldo) > 0.005,
                       detalle=f"Saldo de {folio}: {float(saldo):,.2f} MXN"),
            Validacion(regla="monto_no_excede_saldo", ok=monto <= float(saldo) + 0.01,
                       detalle=f"Pago {monto:,.2f} vs saldo {float(saldo):,.2f} MXN"),
            Validacion(regla="referencia_unica", ok=repetida == 0,
                       detalle="Referencia nueva" if repetida == 0 else "La referencia ya existe"),
            Validacion(regla="fecha_valida", ok=fecha_factura <= fecha <= corte,
                       detalle=f"Fecha de pago {fecha} (factura {fecha_factura}, corte {corte})"),
        ]  # fmt: skip
        payload = {"factura_id": fid, "folio": folio, "monto": round(monto, 2), "metodo": metodo,
                   "referencia": referencia, "fecha": fecha}  # fmt: skip
        detalle = {"factura": folio, "cliente": cliente, "monto": round(monto, 2),
                   "metodo": metodo, "referencia": referencia, "fecha": fecha,
                   "saldo_despues": round(float(saldo) - monto, 2)}  # fmt: skip
        return registrar_propuesta(
            ctx, "registrar_pago", payload=payload, detalle=detalle, validaciones=validaciones,
            resumen=f"Registrar pago de {monto:,.2f} MXN a {folio} ({cliente})",
        )  # fmt: skip
