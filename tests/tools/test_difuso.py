"""Resolución difusa de entidades: única cuando es clara, candidatos si no."""

from __future__ import annotations

import pytest

from backend.tools.difuso import normalizar, resolver
from data.generator import catalogo as cat

PRODUCTOS = [(i, p.nombre, p.sku) for i, p in enumerate(cat.PRODUCTOS)]
CLIENTES = [
    (1, "Constructora Norte S.A. de C.V.", "C0001"),
    (4, "Constructora Norteña del Bajío S.A. de C.V.", "C0004"),
    (9, "Constructora Pérez S.A. de C.V.", "C0009"),
    (12, "Distribuidora del Golfo S.A. de C.V.", "C0012"),
]


def _nombre(texto, candidatos):
    r = resolver(texto, candidatos)
    assert r.estado == "unico", (texto, r)
    return r.candidatos[0].nombre


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("varilla del 3/8", 'Varilla corrugada 3/8" G42'),
        ("VAR-038", 'Varilla corrugada 3/8" G42'),
        ("var-038", 'Varilla corrugada 3/8" G42'),
        ("varilla 1/2", 'Varilla corrugada 1/2" G42'),
        ("lamina galbanizada 24", "Lámina galvanizada cal. 24"),
        ("clavo 3", 'Clavo estándar 3"'),
        ("alambre recocido 16", "Alambre recocido cal. 16"),
    ],
)
def test_productos_unicos(texto, esperado):
    assert _nombre(texto, PRODUCTOS) == esperado


@pytest.mark.parametrize("texto", ["lamina galvanizada", "alambron", "malla"])
def test_productos_ambiguos_regresan_candidatos(texto):
    r = resolver(texto, PRODUCTOS)
    assert r.estado == "ambiguo" and len(r.candidatos) >= 2


def test_medida_inexistente_no_adivina():
    r = resolver("varilla 7/8", PRODUCTOS)
    assert r.estado != "unico"


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("constructora nrte", "Constructora Norte S.A. de C.V."),
        ("Constructora Norte", "Constructora Norte S.A. de C.V."),
        ("constructora norteña", "Constructora Norteña del Bajío S.A. de C.V."),
        ("golfo", "Distribuidora del Golfo S.A. de C.V."),
        ("C0004", "Constructora Norteña del Bajío S.A. de C.V."),
    ],
)
def test_clientes(texto, esperado):
    assert _nombre(texto, CLIENTES) == esperado


def test_ambiguo_y_ninguno():
    assert resolver("constructora", CLIENTES).estado == "ambiguo"
    assert resolver("ferretería xyz", CLIENTES).estado == "ninguno"
    assert resolver("   ", CLIENTES).estado == "ninguno"


def test_coincidir_solo_en_el_giro_no_basta():
    otros = [(1, "Distribuidora Molina S.A. de C.V.", "C1"), (2, "Ferretería Olmos", "C2")]
    assert resolver("Distribuidora del Golfo", otros).estado == "ninguno"
    assert resolver("Ferretería Gómez", otros).estado == "ninguno"
    assert resolver("ferreteria olmo", otros).estado == "unico"


def test_normalizar_quita_acentos_y_razon_social():
    assert normalizar("Ferretería del Norte, S.A. de C.V.") == "ferreteria norte"
