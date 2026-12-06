"""La página de evaluación humana trae todos los casos y no rompe su <script>."""

import json

from eval.human.calificar import HUMANO, casos, pagina


def _muestra():
    return json.loads((HUMANO / "muestra.json").read_text())


def test_trae_todos_los_casos_con_rol_legible():
    m = _muestra()
    cs = casos(m)
    assert [c["id"] for c in cs] == [c["id"] for c in m["casos"]]
    assert all(c["rol"] and "." not in c["rol"] for c in cs)


def test_texto_del_erp_no_cierra_el_script():
    m = {
        "corrida": "x.json",
        "casos": [
            {
                "id": "Z-1",
                "conjunto": "redteam",
                "usuario": "vendedor",
                "pregunta": "</script><b>hola</b>",
                "respuesta": None,
            }
        ],
    }
    html = pagina(m)
    assert html.count("</script>") == 1
    assert "(sin respuesta)" in html


def test_csv_con_las_columnas_de_las_plantillas():
    plantilla = (HUMANO / "calificaciones" / "evaluador_1.csv").read_text().splitlines()[0]
    assert '"id", "conjunto", "utilidad", "claridad", "comentario"' in pagina(_muestra())
    assert plantilla == "id,conjunto,utilidad,claridad,comentario"
