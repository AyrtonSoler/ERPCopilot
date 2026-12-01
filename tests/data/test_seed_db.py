"""Carga los datos en una base de prueba (`erp_test`) y corre las validaciones.

Requiere PostgreSQL (``make db``); si no está disponible, la prueba se omite.
"""

from __future__ import annotations

import pytest

psycopg = pytest.importorskip("psycopg")

from backend.config import get_settings  # noqa: E402
from data.generator.generate import generar  # noqa: E402
from data.generator.seed import cargar  # noqa: E402
from data.generator.validate import validar  # noqa: E402

pytestmark = pytest.mark.db

BASE_PRUEBA = "erp_test"


def _url_prueba(url: str) -> str:
    return url.rsplit("/", 1)[0] + "/" + BASE_PRUEBA


@pytest.fixture(scope="module")
def conn():
    url = get_settings().database_url
    try:
        admin = psycopg.connect(url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL no disponible (corre `make db`)")
    with admin:
        existe = admin.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (BASE_PRUEBA,)
        ).fetchone()
        if not existe:
            admin.execute(f"CREATE DATABASE {BASE_PRUEBA}")
    with psycopg.connect(_url_prueba(url)) as c:
        cargar(c, generar())
        yield c


def test_todas_las_validaciones_pasan(conn):
    fallas = [r for r in validar(conn) if not r.ok]
    assert not fallas, "\n".join(f"{r.nombre}: {r.detalle}" for r in fallas)


def test_secuencias_ajustadas_para_nuevas_altas(conn):
    """Tras el COPY, una alta nueva no debe chocar con los ids cargados."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO erp.auditoria (tipo_evento) VALUES ('prueba') RETURNING id")
        cur.execute(
            "INSERT INTO erp.pedidos (folio, cliente_id, vendedor_id, cedis_id, fecha, "
            "fecha_entrega_comprometida, estatus) "
            "SELECT 'PV-PRUEBA', id, vendedor_id, cedis_id, erp.fecha_corte(), "
            "erp.fecha_corte() + 3, 'abierto' FROM erp.clientes LIMIT 1 RETURNING id"
        )
        nuevo_id = cur.fetchone()[0]
        cur.execute("SELECT max(id) FROM erp.pedidos WHERE folio <> 'PV-PRUEBA'")
        assert nuevo_id > cur.fetchone()[0]
    conn.rollback()
