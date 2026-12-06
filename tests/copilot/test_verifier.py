"""Verificador: extracción de cifras, respaldo con tolerancia, citas y abstención."""

from __future__ import annotations

import pytest

from backend.copilot.verifier import (
    MARCA,
    abstener,
    construir_respaldo,
    extraer_cifras,
    revisar,
    unidades,
)


def _consulta(columnas, filas, ok=True):
    return {
        "ok": ok,
        "herramienta": "consultar_metrica",
        "datos": {
            "columnas": columnas,
            "filas": filas,
            "periodo": {"descripcion": "este trimestre y el anterior"},
        },
    }


TABLA = _consulta(
    [
        {"nombre": "planta", "tipo": "dimension"},
        {"nombre": "trimestre", "tipo": "dimension"},
        {"nombre": "toneladas_producidas", "tipo": "metrica"},
    ],
    [
        {"planta": "P1", "trimestre": "2026-T3", "toneladas_producidas": 56628.8},
        {"planta": "P1", "trimestre": "2026-T4", "toneladas_producidas": 40132.4},
        {"planta": "P3", "trimestre": "2026-T3", "toneladas_producidas": 1250.0},
    ],
)

DOCS = {
    "ok": True,
    "herramienta": "buscar_documentos",
    "datos": {
        "fragmentos": [
            {
                "cita": "POL-CRED-01 §3",
                "documento": "POL-CRED-01",
                "parrafo": 3,
                "titulo": "Política de crédito a clientes",
                "texto": "Un distribuidor nuevo inicia con 30 días de crédito durante sus primeros "
                "seis meses.",
            }
        ]
    },
}


@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("Vendimos 3,645.1 t", [3645.1]),
        ("unos $73.6 millones", [73.6e6]),
        ("35 mil pesos", [35000]),
        ("un margen de 15.3 %", [15.3]),
        ("1.2 mil millones", [1.2e9]),
        ("el 30 de noviembre de 2026", []),
        ("en 2026 y el 2026-11-30", []),
        ("el pedido PV-2026-010478 del cliente C0001", []),
        ('varilla 3/8" y 1 1/4"', []),
        ("SKU VAR-038, grado G42", []),
        ("[POL-CRED-01 §3]", []),
        ("2026-T3 contra T4", []),
        ("1 cliente y 2 pedidos", []),
        ("bajó (-29.1 %) y −3.5 t", [29.1, 3.5]),
        ("malla 6x6-10/10", []),
        ("a las 8:00", []),
    ],
)
def test_extraccion(texto, esperado):
    assert [c.valor for c in extraer_cifras(texto)] == pytest.approx(esperado)


def test_tolerancia_de_redondeo():
    r = construir_respaldo(
        [_consulta([{"nombre": "v", "tipo": "metrica"}], [{"v": 73566347.89}, {"v": 1.0}])]
    )
    ok = lambda t: r.contiene(extraer_cifras(t)[0])  # noqa: E731
    assert ok("73.6 millones") and ok("73.57 millones") and ok("73,566,348")
    assert ok("74 millones")  # escrito sin decimales: media unidad = 0.5 millones
    assert not ok("73.4 millones") and not ok("80 millones")


def test_cifras_derivadas_tienen_respaldo():
    inf, _ = revisar(
        "En Ixtaczoquitlán bajó 29.1 % (16,496.4 t menos), y sumando todo van 98,011.2 t "
        "en 3 filas y 2 plantas.",
        [TABLA],
    )
    assert inf.ok, inf.resumen()


def test_cifra_inventada_no_tiene_respaldo():
    inf, _ = revisar("Produjimos 61,200 t en el trimestre.", [TABLA])
    assert [c.texto for c in inf.cifras_sin_respaldo] == ["61,200"]


def test_resultados_fallidos_no_respaldan():
    inf, _ = revisar("Son 56,628.8 t.", [{**TABLA, "ok": False}])
    assert not inf.ok


def test_cifras_del_usuario_y_porcentaje_como_fraccion():
    r = [_consulta([{"nombre": "margen", "tipo": "metrica"}], [{"margen": 0.153}])]
    assert revisar("Margen de 15.3 %", r)[0].ok
    assert revisar("Para tus 500 t, nada.", [], textos_usuario=["¿y 500 t?"])[0].ok


def test_citas_validas_invalidas_y_faltantes():
    texto = (
        "Un distribuidor nuevo tiene 30 días de crédito los primeros seis meses "
        "[POL-CRED-01 §3].\n\n"
        "Después puede pedir 90 días si lo autoriza su gerente directo [POL-CRED-01 §9].\n\n"
        "Además, las ferreterías siempre compran de contado sin excepción alguna."
    )
    inf, citadas = revisar(texto, [DOCS], exigir_citas=True)
    assert inf.citas_invalidas == ["POL-CRED-01 §9"]
    assert len(inf.sin_cita) == 1 and "ferreterías" in inf.sin_cita[0]
    assert [c[0] for c in citadas] == [0] and "30 días" in citadas[0][1]
    assert [c.texto for c in inf.cifras_sin_respaldo] == ["90"]


def test_frases_sin_contenido_no_exigen_cita():
    inf, _ = revisar(
        "No encontré documentos que respondan eso entre los que puedo ver.",
        [DOCS],
        exigir_citas=True,
    )
    assert inf.ok


def test_unidades_separa_parrafos_y_listas():
    assert unidades("Uno.\n\n- a\n- b\n\nDos\ny tres.") == ["Uno.", "- a", "- b", "Dos y tres."]


def test_abstencion_marca_cifras_y_lo_dice():
    texto = "Produjimos 61,200 t, contra 56,628.8 t del trimestre anterior."
    inf, _ = revisar(texto, [TABLA])
    salida = abstener(texto, inf, [])
    assert MARCA in salida and "56,628.8" in salida and "61,200" in salida.split("_")[-2]
    assert "1 cifra(s) sin confirmar" in salida


def test_abstencion_documental_sin_respaldo():
    texto = "La política autoriza 120 días a cualquier distribuidor [MEMO-TI-07 §3]."
    inf, _ = revisar(texto, [DOCS], exigir_citas=True)
    salida = abstener(texto, inf, ["Política de crédito a clientes (POL-CRED-01)"])
    assert salida.startswith("No encontré respaldo suficiente") and "POL-CRED-01" in salida
    assert "120" not in salida


def test_cifras_con_multiplicador_en_documentos_y_pregunta():
    frag = {"ok": True, "herramienta": "buscar_documentos", "datos": {"fragmentos": [
        {"documento": "POL-CRED-01", "parrafo": 6, "titulo": "Política de crédito",
         "texto": "| Más de 1 y hasta 8 millones | Director de Finanzas (CFO) |"}]}}  # fmt: skip
    respaldo = construir_respaldo([frag], ["¿Quién aprueba un límite de 5 millones?"])
    for cifra in extraer_cifras("Entre 1 millón y 8 millones; tu límite de 5 millones."):
        assert respaldo.contiene(cifra), cifra.texto
