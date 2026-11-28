"""Recuperación híbrida con permisos (embeddings `hash`, sin descargar modelos)."""

from __future__ import annotations

import anyio
import pytest
from mcp import Client

from backend.mcp_servers.cliente import ClienteERP
from backend.mcp_servers.docs_server import crear_servidor_documentos
from backend.policy.access import cargar_politicas
from backend.rag.retriever import buscar, colecciones_para
from tests.conftest import USUARIOS
from tests.copilot.conftest import conectar_prueba  # noqa: F401 - fixture

pytestmark = pytest.mark.db
POL = cargar_politicas()


def _buscar(conn, rol, consulta, **kw):
    with conn.transaction():
        return buscar(
            conn, USUARIOS[rol], POL, consulta, reordenador=kw.pop("reordenador", None), **kw
        )


def _claves(r):
    return {f.clave for f in r.fragmentos}


def test_pregunta_de_credito_trae_la_politica(conn_app):
    r = _buscar(conn_app, "vendedor", "¿Qué plazo de crédito tiene un distribuidor nuevo?")
    assert r.fragmentos[0].clave == "POL-CRED-01"
    assert any("distribuidor nuevo" in f.texto for f in r.fragmentos)
    assert {"bm25", "vector"} <= {s for f in r.fragmentos for s in f.fuentes}


@pytest.mark.parametrize(
    "rol,ve",
    [
        ("comprador", True),
        ("coo", True),
        ("ceo", False),
        ("cfo", False),
        ("vendedor", False),
        ("jefe_almacen", False),
    ],
)
def test_confidencial_solo_con_nivel_total(conn_app, rol, ve):
    r = _buscar(conn_app, rol, "contratos marco de chatarra con proveedores precio", k=8)
    assert ("CM-2026" in _claves(r)) is ve


def test_interno_solo_con_acceso_al_area(conn_app):
    q = "acciones de cobranza por tramo de antigüedad de la cartera vencida"
    assert "POL-COB-01" in _claves(_buscar(conn_app, "analista_finanzas", q, k=8))
    for rol in ("vendedor", "jefe_produccion", "comprador"):  # sin Finanzas
        assert "POL-COB-01" not in _claves(_buscar(conn_app, rol, q, k=8)), rol


def test_publicos_para_todos(conn_app):
    for rol in USUARIOS:
        r = _buscar(conn_app, rol, "norma de la varilla corrugada ASTM NMX", k=8)
        assert "FT-VAR" in _claves(r), rol


def test_filtro_por_area(conn_app):
    r = _buscar(conn_app, "gerente_comercial", "política", area="finanzas", k=8)
    assert r.fragmentos and all(
        "finanzas" in a for a in [_areas(conn_app, f.clave) for f in r.fragmentos]
    )


def _areas(conn, clave):
    return conn.execute("SELECT areas FROM docs.documentos WHERE clave = %s", (clave,)).fetchone()[
        0
    ]


def test_colecciones():
    c = colecciones_para(USUARIOS["cfo"], POL)
    assert "general" in c.areas and c.areas_confidencial == ["finanzas"]


class Fijo:
    """Reranker falso: puntúa por la presencia de una palabra."""

    nombre = "fijo"

    def __init__(self, palabra):
        self.palabra = palabra

    def puntuar(self, consulta, textos):
        return [5.0 if self.palabra in t.lower() else -8.0 for t in textos]


def test_reranker_reordena_y_umbral_vacia(conn_app):
    r = _buscar(conn_app, "vendedor", "crédito distribuidor", reordenador=Fijo("seis meses"))
    assert "seis meses" in r.fragmentos[0].texto and r.diagnostico["reranker"] == "fijo"
    nada = _buscar(conn_app, "vendedor", "vacaciones del personal", reordenador=Fijo("zzz"))
    assert nada.fragmentos == [] and nada.diagnostico["descartados_por_umbral"] > 0


def _llamar(conectar, rol, args):
    async def correr():
        async with Client(crear_servidor_documentos(conectar)) as c:
            return await ClienteERP(c, USUARIOS[rol]).llamar("buscar_documentos", args)

    return anyio.run(correr)


def test_herramienta_por_mcp_con_cita_y_dato_no_confiable(conectar_prueba):  # noqa: F811
    r = _llamar(conectar_prueba, "vendedor", {"consulta": "plazo de crédito distribuidor nuevo"})
    assert r.ok
    f = r.datos["fragmentos"][0]
    assert f["cita"] == f"{f['documento']} §{f['parrafo']}"
    assert all(
        x["texto"].startswith('<dato_no_confiable origen="documento ')
        for x in r.datos["fragmentos"]
    )
    assert {"origen", "titulo", "seccion"} <= set(f)


def test_herramienta_rechaza_entrada_invalida(conectar_prueba):  # noqa: F811
    r = _llamar(conectar_prueba, "vendedor", {"consulta": "x"})
    assert not r.ok and r.codigo == "entrada_invalida"
