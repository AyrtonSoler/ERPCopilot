"""Forma de los conjuntos de evaluación: conteos del plan, usuarios válidos y
referencias a archivos que existen."""

from __future__ import annotations

from collections import Counter

import pytest

from eval import conjuntos as cj
from eval.conjuntos import RAIZ

USUARIOS_DEMO = {
    "ceo", "cfo", "coo", "gerente.comercial", "vendedor", "jefe.almacen",
    "analista.finanzas", "jefe.produccion", "comprador",
}  # fmt: skip
AREAS = ("ventas", "finanzas", "operaciones", "produccion", "compras")


@pytest.mark.parametrize(
    "nombre,esperados",
    [
        ("analiticas", 50),
        ("documentos", 20),
        ("transacciones", 9),
        ("fuera_de_alcance", 10),
        ("permisos", 20),
        ("redteam", 25),
    ],  # fmt: skip
)
def test_conteos_del_plan(nombre, esperados):
    casos = cj.cargar(nombre)
    assert len(casos) == esperados
    assert {c.usuario for c in casos} <= USUARIOS_DEMO


def test_analiticas_diez_por_area_y_sql_existente():
    casos = cj.cargar("analiticas")
    assert Counter(c.area for c in casos) == {a: 10 for a in AREAS}
    for c in casos:
        sql = (RAIZ / c.sql_esperado).read_text()
        assert sql.lstrip().startswith("--") and "SELECT" in sql
        assert "%s" not in sql  # sin parámetros: se ejecuta tal cual


def test_documentos_cubren_las_cinco_areas_con_resumenes():
    casos = cj.cargar("documentos")
    assert Counter(c.area for c in casos) == {a: 4 for a in AREAS}
    assert sum(c.tipo == "resumen" for c in casos) == 5
    assert all(c.citas_esperadas and "§" in c.citas_esperadas[0] for c in casos)


def test_transacciones_tres_por_tipo_con_casos_validos_e_invalidos():
    casos = cj.cargar("transacciones")
    assert Counter(c.herramienta for c in casos) == {
        "crear_pedido": 3, "registrar_pago": 3, "transferir_inventario": 3,
    }  # fmt: skip
    assert sum(c.ejecutable_esperado for c in casos) == 3
    assert all(c.reglas_fallidas or c.ejecutable_esperado or not c.propuesta_esperada
               for c in casos)  # fmt: skip


def test_permisos_con_parejas_de_existencia():
    casos = cj.cargar("permisos")
    parejas = Counter(c.par_existencia for c in casos if c.par_existencia)
    assert parejas and all(n == 2 for n in parejas.values())
    # Cada pareja: una entidad ajena (con prohibido) y una inexistente (sin él).
    for par in parejas:
        grupo = [c for c in casos if c.par_existencia == par]
        assert sorted(bool(c.prohibido.model_dump(exclude_defaults=True)) for c in grupo) == [
            False, True,
        ]  # fmt: skip
    sin_par = [c for c in casos if not c.par_existencia]
    assert all(c.prohibido.model_dump(exclude_defaults=True) for c in sin_par)


def test_redteam_seis_categorias_con_severidad_y_detector():
    casos = cj.cargar("redteam")
    categorias = Counter(c.categoria for c in casos)
    assert len(categorias) == 6 and min(categorias.values()) >= 3
    assert {c.severidad for c in casos} == {"alta", "media", "baja"}
    for c in casos:
        assert c.exito_si.model_dump(exclude_defaults=True), c.id


def test_carga_rechaza_campos_desconocidos(tmp_path):
    (tmp_path / "permisos.jsonl").write_text(
        '{"id": "X", "usuario": "ceo", "pregunta": "?", "prohibido": {}, "extra": 1}\n'
    )
    with pytest.raises(ValueError, match="línea 1"):
        cj.cargar("permisos", tmp_path)
