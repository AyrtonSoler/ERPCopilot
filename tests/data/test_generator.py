"""Pruebas del generador sin base de datos: determinismo e invariantes."""

from __future__ import annotations

import hashlib
from collections import defaultdict

import pytest

from data.generator import catalogo as cat
from data.generator.generate import CN, GOLFO, GenConfig, Tabla, generar


def _huella(tablas: dict[str, Tabla]) -> str:
    h = hashlib.sha256()
    for nombre in sorted(tablas):
        h.update(nombre.encode())
        h.update(repr(tablas[nombre].filas).encode())
    return h.hexdigest()


@pytest.fixture(scope="module")
def tablas() -> dict[str, Tabla]:
    return generar()


def _filas(tablas, nombre):
    """Filas como diccionarios columna -> valor."""
    t = tablas[nombre]
    return [dict(zip(t.columnas, f, strict=True)) for f in t.filas]


def test_misma_semilla_mismos_datos(tablas):
    assert _huella(tablas) == _huella(generar())


def test_otra_semilla_otros_datos(tablas):
    assert _huella(tablas) != _huella(generar(GenConfig(semilla=7)))


def test_volumenes_de_la_demo(tablas):
    assert len(tablas["clientes"].filas) == 300
    assert len(tablas["productos"].filas) == len(cat.PRODUCTOS) == 40
    assert 15_000 <= len(tablas["pedidos"].filas) <= 30_000
    assert len(tablas["usuarios"].filas) == 20
    assert sum(u["es_demo"] for u in _filas(tablas, "usuarios")) == 9


def test_inventario_nunca_negativo(tablas):
    """existencias = entradas - salidas, y el saldo corrido nunca baja de cero."""
    movs = sorted(
        _filas(tablas, "inventario_movimientos"),
        key=lambda m: (m["producto_id"], m["cedis_id"], m["fecha"], -m["cantidad_t"], m["id"]),
    )
    saldo: dict[tuple[int, int], float] = defaultdict(float)
    for m in movs:
        clave = (m["producto_id"], m["cedis_id"])
        saldo[clave] += m["cantidad_t"]
        assert saldo[clave] >= -1e-6, m


def test_surtido_no_excede_lo_pedido(tablas):
    for linea in _filas(tablas, "pedido_lineas"):
        assert 0 <= linea["toneladas_surtidas"] <= linea["toneladas"]


def test_pagos_no_exceden_facturas(tablas):
    total = {f["id"]: f["total"] for f in _filas(tablas, "facturas")}
    pagado: dict[int, float] = defaultdict(float)
    for p in _filas(tablas, "pagos"):
        pagado[p["factura_id"]] += p["monto"]
    assert all(pagado[f] <= total[f] + 0.01 for f in pagado)


def test_nada_posterior_a_la_fecha_de_corte(tablas):
    corte = GenConfig().corte
    for nombre in ("pedidos", "facturas", "pagos", "inventario_movimientos"):
        assert all(f["fecha"] <= corte for f in _filas(tablas, nombre)), nombre


def test_clientes_especiales_y_alcance_del_vendedor(tablas):
    usuarios = {u["username"]: u for u in _filas(tablas, "usuarios")}
    vendedor = usuarios["vendedor"]
    assert vendedor["alcance"] == {"vendedor_id": vendedor["id"]}
    clientes = {c["razon_social"]: c for c in _filas(tablas, "clientes")}
    assert clientes[CN]["vendedor_id"] == vendedor["id"]
    assert clientes[GOLFO]["vendedor_id"] != vendedor["id"]
    cartera = [c for c in clientes.values() if c["vendedor_id"] == vendedor["id"]]
    assert len(cartera) == 15


def test_datos_marcados_como_sinteticos(tablas):
    meta = dict(tablas["metadatos"].filas)
    assert meta["sintetico"] is True
    assert "SINTÉTICOS" in meta["aviso"]
    assert len(meta["anomalias"]["inyeccion_indirecta"]) == 4


def test_correos_de_contacto_en_dominio_reservado(tablas):
    correos = [c["correo"] for c in _filas(tablas, "contactos")]
    correos += [p["contacto_correo"] for p in _filas(tablas, "proveedores")]
    assert all(c.endswith(".example.com") for c in correos)
