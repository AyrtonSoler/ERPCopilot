"""El catálogo semántico carga, es consistente y no expone datos de personas."""

from __future__ import annotations

from backend.semantic.catalog import IDENT, cargar_catalogo


def test_catalogo_carga_y_es_consistente():
    cat = cargar_catalogo()
    assert len(cat.metricas) >= 30
    for m in cat.metricas.values():
        assert IDENT.match(m.nombre)
        for b in cat.bases(m.nombre):
            assert b.hecho in cat.hechos


def test_cada_area_tiene_metricas():
    areas = {m.area for m in cargar_catalogo().metricas.values()}
    assert areas == {"ventas", "operaciones", "finanzas", "produccion", "compras"}


def test_metricas_canonicas_del_diseno():
    nombres = set(cargar_catalogo().metricas)
    assert {"ventas_netas", "toneladas_despachadas", "dias_cartera", "margen_bruto"} <= nombres


def test_no_hay_dimension_de_personas():
    """Sin rankings de vendedores ni datos de empleados (RH fuera del alcance)."""
    dims = cargar_catalogo().dimensiones
    assert "vendedor" not in dims
    assert not any("empleado" in d for d in dims)


def test_margen_y_costos_son_confidenciales():
    cat = cargar_catalogo()
    for n in ("margen_bruto", "margen_pct", "costo_ventas", "descuento_promedio", "gasto_compras"):
        assert cat.metricas[n].sensibilidad == "confidencial", n
