"""Fixtures compartidas.

Las pruebas marcadas `db` cargan los datos sintéticos una vez por sesión en
una base aparte (`erp_test`) para no tocar la de desarrollo. Si PostgreSQL no
está disponible (``make db``), se omiten.
"""

from __future__ import annotations

import os

import pytest

# Las pruebas no descargan modelos: documentos con embeddings `hash`, sin
# reranker y sin el clasificador de inyección (las reglas sí corren). Presidio
# sí corre: su modelo de spaCy es un paquete instalado, no una descarga.
os.environ.setdefault("RAG_RERANKER", "ninguno")
os.environ.setdefault("GUARDRAIL_INYECCION_MODELO", "ninguno")

from backend.config import get_settings
from backend.policy.access import Usuario

BASE_PRUEBA = "erp_test"


def _url_prueba(url: str) -> str:
    return url.rsplit("/", 1)[0] + "/" + BASE_PRUEBA


@pytest.fixture(scope="session")
def conn_admin():
    psycopg = pytest.importorskip("psycopg")
    from data.generator.generate import generar
    from data.generator.seed import cargar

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
    from backend.rag.embeddings import EmbebedorHash
    from backend.rag.ingest import cargar_documentos

    with psycopg.connect(_url_prueba(url)) as c:
        cargar(c, generar())
        cargar_documentos(c, EmbebedorHash())
        c.commit()
        yield c


@pytest.fixture
def conn_app(conn_admin):
    """Conexión como `erp_app` (sujeta a RLS) a la base de prueba."""
    import psycopg

    with psycopg.connect(_url_prueba(get_settings().app_database_url)) as c:
        yield c


# Usuarios de demo tal como los genera data/generator (ids 1-9 en ese orden).
USUARIOS = {
    "ceo": Usuario(1, "ceo", "CEO demo", "ceo", "direccion_general", "direccion"),
    "cfo": Usuario(2, "cfo", "CFO demo", "cfo", "finanzas", "direccion"),
    "coo": Usuario(3, "coo", "COO demo", "coo", "operaciones", "direccion"),
    "gerente_comercial": Usuario(
        4, "gerente.comercial", "Gerente demo", "gerente_comercial", "ventas", "gerencia"
    ),
    "vendedor": Usuario(
        5, "vendedor", "Vendedor demo", "vendedor", "ventas", "operativo", {"vendedor_id": 5}
    ),
    "jefe_almacen": Usuario(
        6,
        "jefe.almacen",
        "Almacén demo",
        "jefe_almacen",
        "operaciones",
        "operativo",
        {"cedis": ["SIL"]},
    ),
    "analista_finanzas": Usuario(
        7, "analista.finanzas", "Analista demo", "analista_finanzas", "finanzas", "operativo"
    ),
    "jefe_produccion": Usuario(
        8,
        "jefe.produccion",
        "Producción demo",
        "jefe_produccion",
        "produccion",
        "gerencia",
        {"plantas": ["P1"]},
    ),
    "comprador": Usuario(9, "comprador", "Comprador demo", "comprador", "compras", "operativo"),
}


@pytest.fixture
def usuarios() -> dict[str, Usuario]:
    return USUARIOS


@pytest.fixture
def restaurar_erp(conn_admin):
    """Deshace lo que escriban las aprobaciones de una prueba (pedidos, pagos,
    movimientos de inventario y estatus de facturas), para que el resto de la
    suite vea los datos sembrados."""
    tablas = ["pedido_lineas", "pagos", "inventario_movimientos", "pedidos"]
    conn_admin.rollback()
    maximos = {
        t: conn_admin.execute(f"SELECT coalesce(max(id), 0) FROM erp.{t}").fetchone()[0]
        for t in tablas
    }
    estatus = conn_admin.execute("SELECT id, estatus FROM erp.facturas").fetchall()
    conn_admin.commit()
    yield
    conn_admin.rollback()
    for t in tablas:
        conn_admin.execute(f"DELETE FROM erp.{t} WHERE id > %s", (maximos[t],))
    with conn_admin.cursor() as cur:
        cur.executemany("UPDATE erp.facturas SET estatus = %s WHERE id = %s",
                        [(e, i) for i, e in estatus])  # fmt: skip
    conn_admin.commit()
