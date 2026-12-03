"""El SQL escrito a mano de cada caso analítico coincide con lo que entrega la
capa semántica para la consulta de referencia, como ese usuario.

Esto valida las dos cosas a la vez: que la respuesta esperada de la evaluación
es correcta (dos caminos independientes llegan a lo mismo) y que la capa
semántica aplica bien el alcance de cada rol (vendedor, almacén, planta).
"""

from __future__ import annotations

import psycopg
import pytest

from backend.config import get_settings
from backend.policy.access import cargar_usuario
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada
from eval import conjuntos as cj
from eval.conjuntos import RAIZ
from eval.metrics.cifras import cobertura_tabla, numeros_de_tablas, valores_esperados
from tests.conftest import _url_prueba

pytestmark = pytest.mark.db

CASOS = cj.cargar("analiticas")


@pytest.fixture(scope="module")
def conn_app_auto(conn_admin):
    with psycopg.connect(_url_prueba(get_settings().app_database_url), autocommit=True) as c:
        yield c


@pytest.mark.parametrize("caso", CASOS, ids=[c.id for c in CASOS])
def test_sql_a_mano_coincide_con_la_capa_semantica(caso, conn_admin, conn_app_auto):
    esperadas = valores_esperados(
        conn_admin.execute((RAIZ / caso.sql_esperado).read_text()).fetchall()
    )
    conn_admin.rollback()
    usuario = cargar_usuario(conn_admin, caso.usuario)
    r = ejecutar_consulta(conn_app_auto, ConsultaEstructurada(**caso.consulta_referencia), usuario)
    obtenidos = numeros_de_tablas([r.model_dump(mode="json")])
    assert esperadas and any(esperadas)
    assert cobertura_tabla(esperadas, obtenidos) == 1.0
    assert len([v for f in esperadas for v in f]) == len(obtenidos)
