"""Transacción del paquete Operaciones: proponer una transferencia entre CEDIS."""

from __future__ import annotations

from backend.db.sesion import transaccion_usuario
from backend.policy.access import CodigoRechazo, Nivel, PermisoDenegado
from backend.tools.base import Contexto, TipoHerramienta, herramienta
from backend.tools.entidades import resolver_cedis, resolver_producto
from backend.tools.transacciones import PropuestaTransaccion, Validacion, registrar_propuesta

MAX_TONELADAS = 1000


@herramienta("transferir_inventario", area="operaciones", tipo=TipoHerramienta.TRANSACCION)
def transferir_inventario(
    ctx: Contexto, producto: str, cedis_origen: str, cedis_destino: str, toneladas: float
) -> PropuestaTransaccion:
    """Propone transferir toneladas de un producto entre dos CEDIS. Valida la
    existencia en el origen. NO la ejecuta: queda pendiente de aprobación."""
    with transaccion_usuario(ctx.conn, ctx.usuario, solo_lectura=False):
        pid, pnombre, sku = resolver_producto(ctx, producto)
        oid, onombre, oclave = resolver_cedis(ctx, cedis_origen)
        did, dnombre, dclave = resolver_cedis(ctx, cedis_destino)
        # Con alcance P solo se despacha desde un CEDIS propio.
        if ctx.acceso("operaciones").nivel is Nivel.ALCANCE and oclave not in (
            ctx.usuario.alcance or {}
        ).get("cedis", []):
            raise PermisoDenegado(
                CodigoRechazo.SIN_ALCANCE,
                f"Solo puedes proponer transferencias que salgan de tu CEDIS; {onombre} no lo es.",
                f"transferir origen={oclave}",
            )
        existencia = ctx.conn.execute(
            "SELECT coalesce((SELECT toneladas FROM erp.existencias "
            "WHERE producto_id = %s AND cedis_id = %s), 0)",
            (pid, oid),
        ).fetchone()[0]
        validaciones = [
            Validacion(regla="cedis_distintos", ok=oid != did,
                       detalle=f"{onombre} -> {dnombre}"),
            Validacion(regla="toneladas_en_rango", ok=0 < toneladas <= MAX_TONELADAS,
                       detalle=f"{toneladas} t (máximo {MAX_TONELADAS} t por transferencia)"),
            Validacion(regla="existencia_en_origen", ok=float(existencia) >= toneladas,
                       detalle=f"{float(existencia):.1f} t disponibles de {sku} en {onombre}"),
        ]  # fmt: skip
        payload = {"producto_id": pid, "sku": sku, "cedis_origen_id": oid,
                   "cedis_destino_id": did, "toneladas": round(toneladas, 3)}  # fmt: skip
        detalle = {"producto": pnombre, "sku": sku, "origen": onombre, "destino": dnombre,
                   "toneladas": round(toneladas, 3)}  # fmt: skip
        return registrar_propuesta(
            ctx, "transferir_inventario", payload=payload, detalle=detalle,
            validaciones=validaciones,
            resumen=f"Transferir {toneladas} t de {sku} de {onombre} a {dnombre}",
        )  # fmt: skip
