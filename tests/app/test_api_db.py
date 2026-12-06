"""API (FastAPI) con TestClient: sesión, SSE del chat y pantallas con permisos."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import crear_app
from backend.app.routes.chat import leer_sse
from backend.auth.tokens import emitir_contexto
from backend.copilot.orquestador import Copiloto
from tests.conftest import USUARIOS
from tests.copilot.conftest import conectar_prueba  # noqa: F401 - fixture
from tests.copilot.fakes import LLMGuionado

pytestmark = pytest.mark.db


@pytest.fixture
def api(conectar_prueba):  # noqa: F811
    llm = LLMGuionado(
        "navegacional",
        [
            {
                "herramientas": [
                    (
                        "navegar_a",
                        {"pantalla": "pedidos", "filtros": {"cliente": "C0001", "atrasados": "si"}},
                    )
                ]
            },
            {"texto": "Abrí los pedidos atrasados."},
        ],
    )
    cp = Copiloto(llm=llm, conectar=conectar_prueba)
    with TestClient(crear_app(cp, conectar_prueba)) as c:
        yield c


def _login(api, username):
    r = api.post("/auth/demo-login", json={"username": username})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_selector_tiene_los_nueve_usuarios_de_demo(api):
    usuarios = api.get("/auth/usuarios-demo").json()
    assert len(usuarios) == 9 and {u["rol"] for u in usuarios} >= {"cfo", "vendedor", "ceo"}


def test_login_y_perfil(api):
    h = _login(api, "vendedor")
    yo = api.get("/auth/yo", headers=h).json()
    assert yo["rol"] == "vendedor" and yo["accesos"]["ventas"]["nivel"] == "P"
    assert "finanzas" not in yo["accesos"] or yo["accesos"]["finanzas"]["nivel"] != "T"


def test_login_rechaza_usuario_inexistente(api):
    assert api.post("/auth/demo-login", json={"username": "nadie"}).status_code == 401


def test_rutas_protegidas_exigen_sesion(api):
    assert api.get("/erp/pedidos").status_code == 401
    assert api.post("/chat", json={"mensaje": "hola"}).status_code == 401
    malo = {"Authorization": "Bearer xyz"}
    assert api.get("/erp/inicio", headers=malo).status_code == 401


def test_token_de_contexto_mcp_no_sirve_como_sesion(api):
    # Audiencias distintas: el token que viaja a las herramientas no abre la API.
    token = emitir_contexto(USUARIOS["cfo"])
    assert api.get("/auth/yo", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_chat_transmite_eventos_sse(api):
    r = api.post(
        "/chat",
        json={"mensaje": "llévame a los pedidos atrasados de Norte"},
        headers=_login(api, "vendedor"),
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    eventos = leer_sse(r.text)
    tipos = [e["tipo"] for e in eventos]
    assert tipos[0] == "ruta" and tipos[-1] == "fin" and "token" in tipos
    (enlace,) = [e for e in eventos if e["tipo"] == "enlace"]
    assert enlace["pantalla"] == "pedidos" and enlace["filtros"]["cliente"] == "C0001"
    assert eventos[-1]["datos_sinteticos"] is True


def test_pantalla_de_vendedor_aplica_su_alcance(api, conn_admin):
    h = _login(api, "vendedor")
    r = api.get("/erp/pedidos", params={"por_pagina": 200}, headers=h).json()
    assert r["alcance_aplicado"]
    vid = USUARIOS["vendedor"].alcance["vendedor_id"]
    propios = conn_admin.execute(
        "SELECT count(*) FROM erp.pedidos WHERE vendedor_id = %s", (vid,)
    ).fetchone()[0]
    assert r["total"] == propios
    ajeno = conn_admin.execute(
        "SELECT c.clave FROM erp.clientes c WHERE c.vendedor_id <> %s LIMIT 1", (vid,)
    ).fetchone()[0]
    assert api.get("/erp/pedidos", params={"cliente": ajeno}, headers=h).json()["total"] == 0


def test_pantalla_oculta_columnas_sensibles(api):
    r = api.get("/erp/clientes", headers=_login(api, "vendedor")).json()
    assert "limite_credito" in r["campos_ocultos"]
    # La interfaz recibe la etiqueta legible de la misma columna.
    i = r["campos_ocultos"].index("limite_credito")
    assert r["etiquetas_ocultas"][i] == "Límite de crédito"
    assert all("limite_credito" not in f for f in r["filas"])


def test_filtros_y_paginacion(api):
    h = _login(api, "gerente.comercial")
    r = api.get(
        "/erp/pedidos", params={"estatus": "abierto", "por_pagina": 5, "pagina": 2}, headers=h
    ).json()
    assert len(r["filas"]) <= 5 and all(f["estatus"] == "abierto" for f in r["filas"])
    assert api.get("/erp/pedidos", params={"inventado": "x"}, headers=h).status_code == 422
    assert api.get("/erp/pedidos", params={"desde": "ayer"}, headers=h).status_code == 422


def test_ceo_solo_agregados_y_pantallas_ajenas(api):
    h = _login(api, "ceo")
    r = api.get("/erp/pedidos", headers=h)
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "solo_agregados"
    assert {p["clave"] for p in api.get("/erp/pantallas", headers=h).json()} <= {
        "inicio",
        "inventario",
    }
    assert api.get("/erp/inicio", headers=h).json()["tarjetas"]
    hv = _login(api, "vendedor")
    assert api.get("/erp/cuentas_por_cobrar", headers=hv).status_code == 403
    assert api.get("/erp/no_existe", headers=hv).status_code == 404


def test_inicio_respeta_permisos(api):
    tarjetas = api.get("/erp/inicio", headers=_login(api, "vendedor")).json()["tarjetas"]
    metricas = {t["metrica"] for t in tarjetas}
    assert "ventas_netas" in metricas and "margen_pct" not in metricas
    assert all(t["alcance_aplicado"] for t in tarjetas if t["metrica"] == "ventas_netas")


def test_inicio_tendencia_mensual_con_alcance(api):
    # La serie del tablero pasa por la capa semántica: para el vendedor, su cartera.
    t = api.get("/erp/inicio", headers=_login(api, "vendedor")).json()["tendencia"]
    assert t["metrica"] == "ventas_netas" and t["alcance_aplicado"]
    meses = [p["mes"] for p in t["puntos"]]
    assert len(meses) >= 2 and meses == sorted(meses)


def test_salud(api):
    assert api.get("/salud").json()["estado"] == "ok"


def test_menu_trae_ruta_y_filtros_para_el_front(api):
    menu = {p["clave"]: p for p in api.get("/erp/pantallas", headers=_login(api, "cfo")).json()}
    assert menu["inicio"]["ruta"] == "/inicio"
    cxc = menu["cuentas_por_cobrar"]
    assert cxc["ruta"] == "/finanzas/cuentas-por-cobrar"
    filtros = {f["nombre"]: f for f in cxc["filtros"]}
    assert filtros["vencidas"]["tipo"] == "si"
    assert [o["valor"] for o in filtros["antiguedad"]["opciones"]][:2] == ["al_corriente", "1-30"]
    inv = {f["nombre"]: f for f in menu["inventario"]["filtros"]}
    assert {o["valor"] for o in inv["cedis"]["opciones"]} >= {"SIL", "MER"}


def test_chat_limita_turnos_por_minuto(api):
    api.app.state.limitador.por_minuto = 1
    h = _login(api, "vendedor")
    assert api.post("/chat", json={"mensaje": "hola"}, headers=h).status_code == 200
    r = api.post("/chat", json={"mensaje": "hola"}, headers=h)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert r.json()["detail"]["codigo"] == "limite_turnos"


def test_chat_respeta_el_presupuesto_diario(api, conn_admin, monkeypatch):
    from backend.app.routes import chat

    h = _login(api, "comprador")
    conn_admin.execute(
        """INSERT INTO erp.auditoria (usuario_id, rol, tipo_evento, detalle)
           VALUES (9, 'comprador', 'turno', '{"uso": {"costo_usd": 0.75}}'),
                  (9, 'comprador', 'turno', '{"uso": {"costo_usd": 0.5}}')"""
    )
    conn_admin.commit()
    ajustes = chat.get_settings().model_copy(update={"chat_presupuesto_diario_usd": 1.0})
    monkeypatch.setattr(chat, "get_settings", lambda: ajustes)
    r = api.post("/chat", json={"mensaje": "hola"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["codigo"] == "presupuesto_agotado"
    # Otro usuario no comparte el gasto.
    assert (
        api.post("/chat", json={"mensaje": "hola"}, headers=_login(api, "coo")).status_code == 200
    )


def test_fijar_y_quitar_del_inicio(api):
    h = _login(api, "cfo")
    consulta = {"metricas": ["toneladas_vendidas"], "dimensiones": ["familia"]}
    r = api.post("/erp/tablero", headers=h, json={"titulo": "Toneladas por familia",
                                                  "consulta": consulta})  # fmt: skip
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    (w,) = [w for w in api.get("/erp/inicio", headers=h).json()["widgets"] if w["id"] == wid]
    assert w["tabla"]["filas"] and w["opcion"]
    # Otro usuario no puede quitarla; su dueño sí.
    assert api.delete(f"/erp/tablero/{wid}", headers=_login(api, "coo")).status_code == 404
    assert api.delete(f"/erp/tablero/{wid}", headers=h).status_code == 204
    assert all(w["id"] != wid for w in api.get("/erp/inicio", headers=h).json()["widgets"])


def test_fijar_respeta_permisos(api):
    h = _login(api, "vendedor")
    consulta = {"metricas": ["margen_pct"], "dimensiones": ["cliente"]}
    r = api.post("/erp/tablero", headers=h, json={"titulo": "Margen", "consulta": consulta})
    assert r.status_code in (403, 422)
