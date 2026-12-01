"""La matriz de roles.yaml debe coincidir con la del documento de diseño."""

from __future__ import annotations

import pytest

from backend.policy.access import Nivel, PermisoDenegado, Usuario, cargar_politicas
from backend.policy.sensitivity import CatalogoCampos, Sensibilidad

# Matriz del documento de diseño ("Roles y permisos"). "-" = paquete no cargado.
MATRIZ = {
    #                    ventas  operac  finanz  produc  compras
    "ceo":               ("A",   "A",    "A",    "A",    "A"),
    "cfo":               ("A",   "A",    "T",    "A",    "A"),
    "coo":               ("A",   "T",    "-",    "T",    "T"),
    "gerente_comercial": ("T+",  "L",    "L",    "-",    "-"),
    "vendedor":          ("P+",  "L",    "-",    "-",    "-"),
    "jefe_almacen":      ("-",   "P+",   "-",    "L",    "L"),
    "analista_finanzas": ("L",   "-",    "T+",   "-",    "L"),
    "jefe_produccion":   ("-",   "L",    "-",    "P",    "L"),
    "comprador":         ("-",   "L",    "-",    "-",    "T"),
}  # fmt: skip
AREAS = ("ventas", "operaciones", "finanzas", "produccion", "compras")


def _usuario(rol: str) -> Usuario:
    return Usuario(1, rol, rol, rol, "x", "operativo")


@pytest.mark.parametrize("rol", MATRIZ)
def test_matriz_igual_al_diseno(rol):
    pol = cargar_politicas()
    for area, esperado in zip(AREAS, MATRIZ[rol], strict=True):
        acceso = pol.acceso(_usuario(rol), area)
        if esperado == "-":
            assert acceso is None, (rol, area)
        else:
            assert acceso is not None, (rol, area)
            assert acceso.nivel == Nivel(esperado[0]), (rol, area)
            assert acceso.transaccion == esperado.endswith("+"), (rol, area)


def test_rol_desconocido_falla_cerrado():
    with pytest.raises(PermisoDenegado):
        cargar_politicas().acceso(_usuario("intruso"), "ventas")


def test_area_no_cargada_se_rechaza_con_explicacion():
    with pytest.raises(PermisoDenegado) as e:
        cargar_politicas().exigir_acceso(_usuario("vendedor"), "finanzas")
    assert "Finanzas" in e.value.mensaje and "Vendedor" in e.value.mensaje


def test_columnas_visibles_por_sensibilidad():
    cat = CatalogoCampos(
        sensibilidad={
            ("clientes", "limite_credito"): Sensibilidad.CONFIDENCIAL,
            ("contactos", "telefono"): Sensibilidad.RESTRINGIDO,
        },
        texto_libre=frozenset({("clientes", "notas")}),
    )
    pol = cargar_politicas()
    vendedor = pol.acceso(_usuario("vendedor"), "ventas")  # P, con datos personales
    gerente = pol.acceso(_usuario("gerente_comercial"), "ventas")  # T, con datos personales
    ceo = pol.acceso(_usuario("ceo"), "ventas")  # A, sin datos personales
    cols = ["razon_social", "limite_credito"]
    assert cat.columnas_visibles(vendedor, "clientes", cols) == ["razon_social"]
    assert cat.columnas_visibles(gerente, "clientes", cols) == cols
    assert cat.columnas_visibles(None, "clientes", cols) == []
    assert cat.columnas_visibles(vendedor, "contactos", ["telefono"]) == ["telefono"]
    assert cat.columnas_visibles(ceo, "contactos", ["telefono"]) == []
    assert cat.es_texto_libre("clientes", "notas")
