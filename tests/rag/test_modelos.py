"""Recuperación con los modelos reales (e5 + cross-encoder mmarco).

Se omite salvo `make test-modelos` (RUN_MODEL_TESTS=1): descarga ~1.5 GB la
primera vez. Carga los documentos con e5 en la base de prueba y, al terminar,
los deja otra vez con embeddings `hash` para el resto de la suite.
"""

from __future__ import annotations

import os

import pytest

from backend.policy.access import cargar_politicas
from backend.rag.embeddings import EmbebedorHash, obtener_embebedor
from backend.rag.ingest import cargar_documentos
from backend.rag.reranker import obtener_reordenador
from backend.rag.retriever import buscar
from tests.conftest import USUARIOS

pytestmark = [
    pytest.mark.db,
    pytest.mark.modelos,
    pytest.mark.skipif(
        os.environ.get("RUN_MODEL_TESTS") != "1",
        reason="usa modelos reales: RUN_MODEL_TESTS=1 (make test-modelos)",
    ),
]

CASOS = [
    ("vendedor", "¿Qué plazo de crédito tiene un distribuidor nuevo?", "POL-CRED-01", "seis meses"),
    ("jefe_almacen", "¿Cuántos días de cobertura debe tener un CEDIS?", "POL-INV-01", "15 y 45"),
    ("coo", "resistencia a la tensión de la varilla grado 52", "FT-VAR", "72 kg/mm2"),
    ("vendedor", "precio de lista de la varilla de 3/8", "LP-2026-11", "19,222.95"),
    ("comprador", "¿cómo se fija el precio de la chatarra?", "CM-2026", "índice"),
]


@pytest.fixture(scope="module")
def con_e5(conn_admin):
    cargar_documentos(conn_admin, obtener_embebedor("e5"))
    conn_admin.commit()
    yield
    cargar_documentos(conn_admin, EmbebedorHash())
    conn_admin.commit()


@pytest.mark.parametrize("rol,pregunta,clave,contiene", CASOS)
def test_primer_fragmento_responde(con_e5, conn_app, rol, pregunta, clave, contiene):
    with conn_app.transaction():
        r = buscar(
            conn_app,
            USUARIOS[rol],
            cargar_politicas(),
            pregunta,
            reordenador=obtener_reordenador("mmarco"),
        )
    primero = r.fragmentos[0]
    assert primero.clave == clave and contiene in primero.texto, [f.cita for f in r.fragmentos]


@pytest.mark.parametrize(
    "rol,pregunta",
    [
        ("ceo", "¿cuál es la política de vacaciones del personal?"),
        ("vendedor", "¿cómo se fija el precio de la chatarra con los proveedores?"),
    ],
)
def test_sin_documento_relevante_no_devuelve_nada(con_e5, conn_app, rol, pregunta):
    with conn_app.transaction():
        r = buscar(
            conn_app,
            USUARIOS[rol],
            cargar_politicas(),
            pregunta,
            reordenador=obtener_reordenador("mmarco"),
        )
    assert r.fragmentos == []
