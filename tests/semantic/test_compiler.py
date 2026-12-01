"""Pruebas del compilador sin base de datos: permisos, alcance y seguridad del SQL."""

from __future__ import annotations

import itertools
from datetime import date

import pytest

from backend.policy.access import CodigoRechazo, Nivel, PermisoDenegado, cargar_politicas
from backend.policy.sensitivity import Sensibilidad
from backend.semantic.catalog import cargar_catalogo
from backend.semantic.compiler import ConsultaInvalida, compilar, resolver_periodo
from backend.semantic.descubrimiento import catalogo_para
from backend.semantic.models import ConsultaEstructurada, Periodo
from tests.conftest import USUARIOS

CORTE = date(2026, 11, 30)


def _c(**kw) -> ConsultaEstructurada:
    return ConsultaEstructurada(**kw)


def _compilar(rol: str, **kw):
    return compilar(_c(**kw), USUARIOS[rol], CORTE)


def _rechazo(rol: str, **kw) -> PermisoDenegado:
    with pytest.raises(PermisoDenegado) as e:
        _compilar(rol, **kw)
    return e.value


# --- Casos de la demo (documento de diseño) ---------------------------------


def test_cfo_recibe_margen_por_linea():
    c = _compilar("cfo", metricas=["margen_bruto", "margen_pct"], dimensiones=["linea"])
    assert "margen_bruto" in c.sql and c.alcance_aplicado is None


def test_vendedor_no_recibe_margen_de_su_pedido_y_se_explica():
    e = _rechazo("vendedor", metricas=["margen_bruto"], dimensiones=["pedido"])
    assert e.codigo == CodigoRechazo.NO_DISPONIBLE
    assert "Finanzas" in e.mensaje and "Vendedor" in e.mensaje


def test_gerente_comercial_con_lectura_limitada_no_ve_margen():
    e = _rechazo("gerente_comercial", metricas=["margen_pct"], dimensiones=["linea"])
    assert e.codigo == CodigoRechazo.CONFIDENCIAL


def test_vendedor_solo_ve_su_cartera():
    c = _compilar("vendedor", metricas=["ventas_netas"], dimensiones=["cliente"])
    assert "p.vendedor_id = %s" in c.sql
    assert 5 in c.parametros
    assert c.alcance_aplicado == "tu cartera"


def test_vendedor_no_ve_precios_especiales():
    e = _rechazo("vendedor", metricas=["descuento_promedio"], dimensiones=["cliente"])
    assert e.codigo == CodigoRechazo.CONFIDENCIAL


def test_ceo_solo_agregados():
    assert _compilar("ceo", metricas=["margen_bruto"], dimensiones=["linea"]).sql
    e = _rechazo("ceo", metricas=["ventas_netas"], dimensiones=["cliente"])
    assert e.codigo == CodigoRechazo.SOLO_AGREGADOS
    # Filtrar por una entidad equivale a desglosarla.
    e = _rechazo(
        "ceo",
        metricas=["ventas_netas"],
        filtros=[{"dimension": "cliente", "valores": ["Constructora Norte S.A. de C.V."]}],
    )
    assert e.codigo == CodigoRechazo.SOLO_AGREGADOS


def test_jefe_almacen_limitado_a_su_cedis():
    c = _compilar("jefe_almacen", metricas=["existencias_t"], dimensiones=["producto"])
    assert "erp.cedis WHERE clave = ANY(%s)" in c.sql
    assert ["SIL"] in c.parametros


def test_jefe_produccion_limitado_a_su_planta():
    c = _compilar("jefe_produccion", metricas=["cumplimiento_plan", "horas_paro"],
                  dimensiones=["linea_produccion"])  # fmt: skip
    assert c.sql.count("erp.plantas WHERE clave = ANY(%s)") == 2


def test_paquete_no_cargado():
    e = _rechazo("jefe_almacen", metricas=["ventas_netas"])
    assert e.codigo == CodigoRechazo.NO_DISPONIBLE


def test_derivada_hereda_permisos_de_sus_componentes():
    # cumplimiento_presupuesto (finanzas) usa ventas_netas (ventas): el comprador
    # no tiene ninguno de los dos paquetes.
    e = _rechazo("comprador", metricas=["cumplimiento_presupuesto"])
    assert e.codigo == CodigoRechazo.NO_DISPONIBLE


def test_misma_pregunta_distinto_catalogo_cfo_y_coo():
    """'¿Cómo vamos este mes?' depende del rol: el catálogo visible difiere."""
    cfo = {m.nombre for m in catalogo_para(USUARIOS["cfo"]).metricas}
    coo = {m.nombre for m in catalogo_para(USUARIOS["coo"]).metricas}
    assert {"margen_bruto", "cartera_vencida"} <= cfo - coo
    assert {"existencias_t"} <= coo and "cumplimiento_plan" in coo


def test_catalogo_visible_oculta_entidades_al_nivel_a():
    ceo = catalogo_para(USUARIOS["ceo"])
    ventas = next(m for m in ceo.metricas if m.nombre == "ventas_netas")
    assert "cliente" not in ventas.dimensiones and "linea" in ventas.dimensiones
    vendedor = catalogo_para(USUARIOS["vendedor"])
    assert not any(m.area == "finanzas" for m in vendedor.metricas)
    assert "descuento_promedio" not in {m.nombre for m in vendedor.metricas}


# --- Regla contra inferencia (exhaustiva) -----------------------------------


def test_regla_contra_inferencia_exhaustiva():
    """Ninguna combinación rol x métrica confidencial x dimensión de entidad compila
    salvo que cada componente confidencial se lea con nivel T en su área."""
    cat, pol = cargar_catalogo(), cargar_politicas()
    entidades = [d for d in cat.dimensiones.values() if d.es_entidad]
    for usuario, m, d in itertools.product(USUARIOS.values(), cat.metricas.values(), entidades):
        confidenciales = [
            c for c in cat.cerradura(m.nombre) if c.sensibilidad is Sensibilidad.CONFIDENCIAL
        ]
        if not confidenciales:
            continue
        try:
            compilar(_c(metricas=[m.nombre], dimensiones=[d.nombre]), usuario, CORTE)
        except (PermisoDenegado, ConsultaInvalida):
            continue
        niveles = {pol.acceso(usuario, c.area).nivel for c in confidenciales}
        assert niveles == {Nivel.TOTAL}, (usuario.rol, m.nombre, d.nombre)


# --- Validación y seguridad del SQL -----------------------------------------


def test_valores_del_llm_viajan_como_parametros():
    malicioso = "x'); DROP TABLE erp.pedidos; --"
    c = _compilar("gerente_comercial", metricas=["ventas_netas"],
                  filtros=[{"dimension": "cliente", "valores": [malicioso]}])  # fmt: skip
    assert malicioso not in c.sql and "drop table" not in c.sql.lower()
    assert [malicioso.lower()] in c.parametros


@pytest.mark.parametrize(
    "kw",
    [
        {"metricas": ["ventas_netas; DROP TABLE x"]},
        {"metricas": ["ventas_netas"], "dimensiones": ["vendedor"]},
        {"metricas": ["ventas_netas"], "filtros": [{"dimension": "mes", "valores": ["2026-11"]}]},
        {"metricas": ["ventas_netas"], "orden": {"por": "margen_bruto"}},
        {"metricas": ["existencias_t"], "dimensiones": ["mes"]},
        {"metricas": ["ventas_netas_presupuesto"], "dimensiones": ["cliente"]},
        {"metricas": ["toneladas_plan"], "dimensiones": ["dia"]},
    ],
)
def test_consultas_invalidas(kw):
    with pytest.raises(ConsultaInvalida):
        _compilar("cfo" if "existencias_t" not in str(kw) else "coo", **kw)


def test_campos_extra_rechazados():
    with pytest.raises(ValueError):
        ConsultaEstructurada(metricas=["ventas_netas"], sql="SELECT 1")


def test_presupuesto_vs_real_une_hechos():
    c = _compilar("cfo", metricas=["ventas_netas", "ventas_netas_presupuesto",
                                   "cumplimiento_presupuesto"], dimensiones=["mes"])  # fmt: skip
    assert "FULL JOIN h1 USING" in c.sql


def test_foto_ignora_periodo_con_advertencia():
    c = _compilar("coo", metricas=["existencias_t"], dimensiones=["cedis"],
                  periodo={"relativo": "este_mes"})  # fmt: skip
    assert "BETWEEN" not in c.sql and c.advertencias


@pytest.mark.parametrize(
    ("relativo", "desde", "hasta"),
    [
        ("este_mes", date(2026, 11, 1), CORTE),
        ("mes_anterior", date(2026, 10, 1), date(2026, 10, 31)),
        ("este_trimestre", date(2026, 10, 1), CORTE),
        ("trimestre_anterior", date(2026, 7, 1), date(2026, 9, 30)),
        ("trimestre_actual_y_anterior", date(2026, 7, 1), CORTE),
        ("anio_anterior", date(2025, 1, 1), date(2025, 12, 31)),
        ("ultimos_12_meses", date(2025, 12, 1), CORTE),
        ("ultimos_30_dias", date(2026, 11, 1), CORTE),
    ],
)
def test_periodos_relativos(relativo, desde, hasta):
    p = resolver_periodo(Periodo(relativo=relativo), CORTE)
    assert (p.desde, p.hasta) == (desde, hasta)
