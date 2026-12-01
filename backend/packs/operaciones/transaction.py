"""Transacción del paquete Operaciones: proponer (y, tras la aprobación, ejecutar)
una transferencia de inventario entre CEDIS."""

from __future__ import annotations

from typing import Any

import psycopg

from backend.db.sesion import transaccion_usuario
from backend.policy.access import CodigoRechazo, Nivel, PermisoDenegado, Politicas, Usuario
from backend.tools.base import Contexto, TipoHerramienta, herramienta
from backend.tools.entidades import resolver_cedis, resolver_producto
from backend.tools.transacciones import (
    PropuestaTransaccion,
    Validacion,
    candado,
    ejecutor,
    registrar_propuesta,
)

MAX_TONELADAS = 1000


def _exigir_origen_propio(usuario: Usuario, pol: Politicas, clave: str, nombre: str) -> None:
    """Con alcance P solo se despacha desde un CEDIS propio."""
    if pol.exigir_acceso(usuario, "operaciones").nivel is Nivel.ALCANCE and clave not in (
        usuario.alcance or {}
    ).get("cedis", []):
        raise PermisoDenegado(
            CodigoRechazo.SIN_ALCANCE,
            f"Solo puedes proponer transferencias que salgan de tu CEDIS; {nombre} no lo es.",
            f"transferir origen={clave}",
        )


def validar_transferencia(
    conn: psycopg.Connection, usuario: Usuario, pol: Politicas, payload: dict[str, Any]
) -> list[Validacion]:
    """Reglas de la transferencia, evaluadas al proponer y otra vez al aprobar."""
    pid, oid, did = payload["producto_id"], payload["cedis_origen_id"], payload["cedis_destino_id"]
    toneladas = float(payload["toneladas"])
    filas = conn.execute(
        "SELECT id, nombre, clave FROM erp.cedis WHERE id = ANY(%s)", ([oid, did],)
    ).fetchall()
    nombres = {i: n for i, n, _ in filas}
    claves = {i: c for i, _, c in filas}
    _exigir_origen_propio(usuario, pol, claves[oid], nombres[oid])
    candado(conn, "existencia", pid, oid)
    existencia = conn.execute(
        "SELECT coalesce((SELECT toneladas FROM erp.existencias "
        "WHERE producto_id = %s AND cedis_id = %s), 0)",
        (pid, oid),
    ).fetchone()[0]
    return [
        Validacion(regla="cedis_distintos", ok=oid != did,
                   detalle=f"{nombres[oid]} -> {nombres[did]}"),
        Validacion(regla="toneladas_en_rango", ok=0 < toneladas <= MAX_TONELADAS,
                   detalle=f"{toneladas} t (máximo {MAX_TONELADAS} t por transferencia)"),
        Validacion(regla="existencia_en_origen", ok=float(existencia) >= toneladas,
                   detalle=f"{float(existencia):.1f} t disponibles de {payload['sku']} "
                           f"en {nombres[oid]}"),
    ]  # fmt: skip


@ejecutor("transferir_inventario", area="operaciones", validar=validar_transferencia)
def ejecutar_transferencia(
    conn: psycopg.Connection, usuario: Usuario, payload: dict[str, Any], transaccion_id: str
) -> dict[str, Any]:
    """Dos movimientos con la misma referencia: salida del origen y entrada al
    destino (la existencia es la suma de movimientos, así que cuadra sola)."""
    referencia = f"TR-{transaccion_id[:8].upper()}"
    corte = conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
    t = float(payload["toneladas"])
    for cedis, tipo, cantidad in (
        (payload["cedis_origen_id"], "transferencia_salida", -t),
        (payload["cedis_destino_id"], "transferencia_entrada", t),
    ):
        conn.execute(
            """INSERT INTO erp.inventario_movimientos
                   (fecha, producto_id, cedis_id, tipo, cantidad_t, referencia)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (corte, payload["producto_id"], cedis, tipo, cantidad, referencia),
        )
    return {"referencia": referencia, "sku": payload["sku"], "toneladas": t, "fecha": corte}


@herramienta("transferir_inventario", area="operaciones", tipo=TipoHerramienta.TRANSACCION)
def transferir_inventario(
    ctx: Contexto, producto: str, cedis_origen: str, cedis_destino: str, toneladas: float
) -> PropuestaTransaccion:
    """Propone transferir toneladas de un producto entre dos CEDIS. Valida la
    existencia en el origen. NO la ejecuta: queda pendiente de aprobación."""
    with transaccion_usuario(ctx.conn, ctx.usuario, solo_lectura=False):
        pid, pnombre, sku = resolver_producto(ctx, producto)
        oid, onombre, oclave = resolver_cedis(ctx, cedis_origen)
        did, dnombre, _ = resolver_cedis(ctx, cedis_destino)
        _exigir_origen_propio(ctx.usuario, ctx.politicas, oclave, onombre)
        payload = {"producto_id": pid, "sku": sku, "cedis_origen_id": oid,
                   "cedis_destino_id": did, "toneladas": round(toneladas, 3)}  # fmt: skip
        validaciones = validar_transferencia(ctx.conn, ctx.usuario, ctx.politicas, payload)
        detalle = {"producto": pnombre, "sku": sku, "origen": onombre, "destino": dnombre,
                   "toneladas": round(toneladas, 3)}  # fmt: skip
        return registrar_propuesta(
            ctx, "transferir_inventario", payload=payload, detalle=detalle,
            validaciones=validaciones,
            resumen=f"Transferir {toneladas} t de {sku} de {onombre} a {dnombre}",
        )  # fmt: skip
