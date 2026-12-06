"""Agregado de la evaluación humana con uno y con varios evaluadores."""

import csv

import pytest

from eval.human.agregar import agregar, leer, markdown

CAMPOS = ["id", "conjunto", "utilidad", "claridad", "comentario"]


def _csv(carpeta, nombre, filas):
    with (carpeta / f"{nombre}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, CAMPOS)
        w.writeheader()
        for i, c, u, cl in filas:
            w.writerow({"id": i, "conjunto": c, "utilidad": u, "claridad": cl, "comentario": ""})


def test_ignora_plantillas_vacias(tmp_path):
    _csv(tmp_path, "evaluador_1", [("A-1", "analiticas", 4, 5), ("D-1", "documentos", 5, 5)])
    _csv(tmp_path, "evaluador_2", [("A-1", "analiticas", "", ""), ("D-1", "documentos", "", "")])
    assert list(leer(tmp_path)) == ["evaluador_1"]


def test_un_evaluador_reporta_medias_sin_acuerdo(tmp_path):
    _csv(tmp_path, "evaluador_1", [("A-1", "analiticas", 3, 4), ("D-1", "documentos", 5, 5)])
    r = agregar(leer(tmp_path))
    assert r["criterios"]["utilidad"]["media"] == pytest.approx(4.0)
    assert r["criterios"]["utilidad"]["alfa"] is None
    assert r["bajas"] == [("A-1", "analiticas")]
    md = markdown(r)
    assert "1 evaluador," in md and "no se puede calcular" in md and "se cumple" in md


def test_una_utilidad_de_1_no_cumple(tmp_path):
    _csv(tmp_path, "evaluador_1", [("A-1", "analiticas", 1, 5), ("D-1", "documentos", 5, 5)])
    _csv(tmp_path, "evaluador_2", [("A-1", "analiticas", 2, 5), ("D-1", "documentos", 5, 5)])
    r = agregar(leer(tmp_path))
    assert r["utilidad_1"] == ["A-1"]
    assert r["criterios"]["utilidad"]["alfa"] is not None
    assert "no se cumple" in markdown(r)
