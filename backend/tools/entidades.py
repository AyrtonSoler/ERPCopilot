"""Resolución de entidades por nombre dentro del alcance del usuario.

Se llama dentro de una transacción ya abierta con `transaccion_usuario`. Los
candidatos se leen con el filtro de alcance aplicado (y RLS detrás), así que
un registro ajeno nunca aparece como sugerencia. "No existe" y "no es tuyo"
producen el mismo mensaje.
"""

from __future__ import annotations

from typing import Any

from backend.policy.access import Nivel
from backend.policy.alcance import condicion_alcance
from backend.tools.base import Aclaracion, Contexto, NoEncontrado
from backend.tools.difuso import resolver


def _resolver(
    ctx: Contexto, texto: str, sql: str, params: list[Any], tipo: str
) -> tuple[int, str, str | None]:
    candidatos = ctx.conn.execute(sql, params).fetchall()
    r = resolver(texto, [(i, n, c) for i, n, c in candidatos])
    if r.estado == "ninguno":
        raise NoEncontrado(f"No encontré {tipo} que coincida con «{texto}» dentro de tu alcance.")
    if r.estado == "ambiguo":
        nombres = [c.nombre for c in r.candidatos]
        raise Aclaracion(
            f"«{texto}» coincide con varios {tipo}s: " + "; ".join(nombres) + ". ¿Cuál es?",
            nombres,
        )
    c = r.candidatos[0]
    return c.id, c.nombre, c.clave


def _filtro_alcance(ctx: Contexto, area: str, columnas: dict[str, str]) -> tuple[str, list[Any]]:
    if ctx.acceso(area).nivel is Nivel.ALCANCE:
        cond, params, _ = condicion_alcance(columnas, ctx.usuario, ctx.politicas, area)
        return f" WHERE {cond}", params
    return "", []


def resolver_cliente(ctx: Contexto, texto: str, area: str) -> tuple[int, str, str]:
    where, params = _filtro_alcance(
        ctx, area, {"vendedor_id": "c.vendedor_id", "cedis": "c.cedis_id"}
    )
    sql = f"SELECT c.id, c.razon_social, c.clave FROM erp.clientes c{where}"
    return _resolver(ctx, texto, sql, params, "cliente")


def resolver_producto(ctx: Contexto, texto: str) -> tuple[int, str, str]:
    sql = "SELECT id, nombre, sku FROM erp.productos"
    return _resolver(ctx, texto, sql, [], "producto")


def resolver_cedis(ctx: Contexto, texto: str) -> tuple[int, str, str]:
    sql = "SELECT id, nombre, clave FROM erp.cedis"
    return _resolver(ctx, texto, sql, [], "CEDIS")


def resolver_linea_produccion(ctx: Contexto, texto: str) -> tuple[int, str, str]:
    where, params = _filtro_alcance(ctx, "produccion", {"plantas": "lp.planta_id"})
    sql = f"SELECT lp.id, lp.nombre, lp.clave FROM erp.lineas_produccion lp{where}"
    return _resolver(ctx, texto, sql, params, "línea de producción")


def resolver_proveedor(ctx: Contexto, texto: str) -> tuple[int, str, str]:
    sql = "SELECT id, razon_social, clave FROM erp.proveedores"
    return _resolver(ctx, texto, sql, [], "proveedor")


def solo_visibles(
    ctx: Contexto, area: str, tabla: str, fila: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Quita de `fila` las columnas de `tabla` que el acceso no permite ver.

    Regresa (fila filtrada, nombres ocultos). Las llaves que no son columnas de
    la tabla (calculadas) pasan tal cual.
    """
    acceso = ctx.acceso(area)
    visibles = set(ctx.campos.columnas_visibles(acceso, tabla, list(fila)))
    ocultos = [k for k in fila if k not in visibles and ctx.campos.de(tabla, k) != "interno"]
    return {k: v for k, v in fila.items() if k not in ocultos}, ocultos
