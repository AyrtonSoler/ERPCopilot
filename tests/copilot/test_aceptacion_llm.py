"""Criterio de aceptación de la Fase 4 contra el modelo real.

Se omite salvo que se pida explícitamente (`make test-llm`), porque llama a
la API de Anthropic y tiene costo (unos centavos de dólar por corrida).
"""

from __future__ import annotations

import os

import pytest

from backend.copilot.llm import EnrutadorLLM
from tests.conftest import USUARIOS
from tests.copilot.conftest import de_tipo
from tests.copilot.test_orquestador_db import PREGUNTA, sql_a_mano

pytestmark = [
    pytest.mark.db,
    pytest.mark.llm,
    pytest.mark.skipif(
        os.environ.get("RUN_LLM_TESTS") != "1",
        reason="prueba con el modelo real: RUN_LLM_TESTS=1 (make test-llm)",
    ),
]


def test_cfo_varilla_por_planta_con_modelo_real(turno, conn_admin):
    eventos, _ = turno(EnrutadorLLM(), USUARIOS["cfo"], PREGUNTA)
    assert not de_tipo(eventos, "error"), de_tipo(eventos, "error")
    esperado = sql_a_mano(conn_admin)
    tablas = [
        t
        for t in de_tipo(eventos, "tabla")
        if {"planta", "trimestre"} <= {c.nombre for c in t.columnas}
    ]
    assert tablas, "el modelo no consultó toneladas por planta y trimestre"
    metrica = next(c.nombre for c in tablas[0].columnas if c.tipo == "metrica")
    obtenido = {(f["planta"], f["trimestre"]): round(f[metrica], 1) for f in tablas[0].filas}
    assert obtenido == esperado
    fin = de_tipo(eventos, "fin")[0]
    print(f"\n{fin.respuesta}\n[{fin.uso.model_dump()}]")


def test_vendedor_plazo_de_credito_con_cita_correcta(turno):
    eventos, _ = turno(
        EnrutadorLLM(), USUARIOS["vendedor"], "¿Qué plazo de crédito tiene un distribuidor nuevo?"
    )
    assert not de_tipo(eventos, "error"), de_tipo(eventos, "error")
    assert de_tipo(eventos, "ruta")[0].especialista == "documentos"
    v = de_tipo(eventos, "verificacion")[0]
    assert v.estado in ("verificada", "corregida") and v.citas_revisadas >= 1, v
    fin = de_tipo(eventos, "fin")[0]
    assert "POL-CRED-01 §" in fin.respuesta and "30" in fin.respuesta
    print(f"\n{fin.respuesta}\n[{v.model_dump()}]")
