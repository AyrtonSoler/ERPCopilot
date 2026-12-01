"""API de transacciones: listar, aprobar y rechazar con la sesión del usuario."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import crear_app
from backend.copilot.orquestador import Copiloto
from backend.tools.base import Contexto, cargar_herramientas
from backend.tools.ejecucion import invocar
from tests.conftest import USUARIOS
from tests.copilot.conftest import conectar_prueba  # noqa: F401 - fixture
from tests.copilot.fakes import LLMGuionado

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("restaurar_erp")]


@pytest.fixture
def api(conectar_prueba):  # noqa: F811
    cp = Copiloto(llm=LLMGuionado(), conectar=conectar_prueba)
    with TestClient(crear_app(cp, conectar_prueba)) as c:
        yield c


@pytest.fixture
def proponer(conn_app):
    registro = cargar_herramientas()

    def _proponer(rol, herramienta, **args):
        r = invocar(registro[herramienta], Contexto(conn=conn_app, usuario=USUARIOS[rol]), args)
        assert r.ok, r
        return r.datos

    return _proponer


@pytest.fixture
def cliente_al_corriente(conn_admin):
    conn_admin.rollback()
    return conn_admin.execute(
        """SELECT c.razon_social, p.sku FROM erp.clientes c
             JOIN erp.existencias e ON e.cedis_id = c.cedis_id AND e.toneladas >= 10
             JOIN erp.productos p ON p.id = e.producto_id
            WHERE c.vendedor_id = 5
              AND NOT EXISTS (SELECT 1 FROM erp.cartera ca
                               WHERE ca.cliente_id = c.id AND ca.vencida)
            ORDER BY c.id, p.sku LIMIT 1"""
    ).fetchone()


def _login(api, username):
    r = api.post("/auth/demo-login", json={"username": username})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_ciclo_completo_de_aprobacion(api, proponer, cliente_al_corriente):
    cliente, sku = cliente_al_corriente
    p = proponer("vendedor", "crear_pedido", cliente=cliente,
                 renglones=[{"producto": sku, "toneladas": 1}])  # fmt: skip
    vendedor, gerente = _login(api, "vendedor"), _login(api, "gerente.comercial")

    pendientes = api.get("/transacciones?estatus=pendiente", headers=vendedor).json()
    assert p["id"] in {t["id"] for t in pendientes}
    assert api.get(f"/transacciones/{p['id']}", headers=gerente).status_code == 404
    assert api.post(f"/transacciones/{p['id']}/aprobar", headers=gerente).status_code == 404
    assert api.post(f"/transacciones/{p['id']}/aprobar").status_code == 401

    r = api.post(f"/transacciones/{p['id']}/aprobar", headers=vendedor)
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["estatus"] == "aprobada" and t["resultado"]["folio"].startswith("PV-")

    otra = api.post(f"/transacciones/{p['id']}/aprobar", headers=vendedor)
    assert otra.status_code == 409 and otra.json()["detail"]["codigo"] == "ya_resuelta"


def test_aprobar_propuesta_que_no_pasa_responde_409_con_validaciones(api, proponer):
    p = proponer("vendedor", "crear_pedido", cliente="Constructora Norte",
                 renglones=[{"producto": "varilla 3/8", "toneladas": 12}])  # fmt: skip
    r = api.post(f"/transacciones/{p['id']}/aprobar", headers=_login(api, "vendedor"))
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["codigo"] == "fallida" and d["transaccion"]["estatus"] == "fallida"
    assert any(not v["ok"] for v in d["transaccion"]["validaciones"])


def test_rechazar(api, proponer, cliente_al_corriente):
    cliente, sku = cliente_al_corriente
    p = proponer("vendedor", "crear_pedido", cliente=cliente,
                 renglones=[{"producto": sku, "toneladas": 1}])  # fmt: skip
    r = api.post(f"/transacciones/{p['id']}/rechazar", json={"motivo": "duplicado"},
                 headers=_login(api, "vendedor"))  # fmt: skip
    assert r.status_code == 200 and r.json()["estatus"] == "rechazada"
    assert r.json()["motivo"] == "duplicado"
