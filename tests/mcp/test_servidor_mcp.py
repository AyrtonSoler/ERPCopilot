"""Herramientas vía cliente MCP (en memoria) con distintos roles.

Cubre el criterio de aceptación de la Fase 3: identidad firmada por el host,
registro por rol, rechazo en servidor aunque el host se equivoque, y respuesta
idéntica para registros ajenos e inexistentes.
"""

from __future__ import annotations

import time

import anyio
import jwt
import psycopg
import pytest
from mcp import Client

from backend.auth.tokens import ALGORITMO, AUDIENCIA, EMISOR, emitir_contexto
from backend.config import get_settings
from backend.mcp_servers.cliente import ClienteERP
from backend.mcp_servers.erp_server import LLAVE_CONTEXTO, crear_servidor
from backend.tools.base import cargar_herramientas, herramientas_para
from tests.conftest import USUARIOS, _url_prueba

pytestmark = pytest.mark.db


@pytest.fixture
def servidor(conn_admin):
    url = _url_prueba(get_settings().app_database_url)
    return crear_servidor(lambda: psycopg.connect(url))


def correr(fn):
    """Ejecuta una corrutina de prueba (sin depender de un plugin async)."""
    return anyio.run(fn)


def _token(**claims):
    base = {
        "sub": "vendedor",
        "uid": 5,
        "rol": "vendedor",
        "exp": int(time.time()) + 60,
        "aud": AUDIENCIA,
        "iss": EMISOR,
    }
    return jwt.encode({**base, **claims}, get_settings().jwt_secret, algorithm=ALGORITMO)


async def _crudo(srv, nombre, args, token=None):
    async with Client(srv) as c:
        meta = {LLAVE_CONTEXTO: token} if token is not None else None
        r = await c.call_tool(nombre, args, meta=meta)
        return r.structured_content


def test_esquemas_sin_identidad_y_con_meta(servidor):
    async def prueba():
        async with Client(servidor) as c:
            return (await c.list_tools()).tools

    tools = correr(prueba)
    del_erp = {n for n, h in cargar_herramientas().items() if h.servidor == "erp"}
    assert {t.name for t in tools} == del_erp and "buscar_documentos" not in del_erp
    for t in tools:
        props = set(t.input_schema.get("properties", {}))
        assert not props & {"usuario", "rol", "usuario_id", "contexto", "token", "ctx", "mcp_ctx"}
        h = cargar_herramientas()[t.name]
        assert t.meta == h.meta and t.meta["area"] == (h.area or "general")


@pytest.mark.parametrize("rol", list(USUARIOS))
def test_host_registra_solo_lo_permitido(servidor, rol):
    async def prueba():
        async with Client(servidor) as c:
            return {t.name for t in await ClienteERP(c, USUARIOS[rol]).herramientas()}

    esperadas = {h.nombre for h in herramientas_para(USUARIOS[rol]) if h.servidor == "erp"}
    assert correr(prueba) == esperadas


@pytest.mark.parametrize(
    "token",
    [
        None,
        "basura",
        _token(exp=int(time.time()) - 10),  # vencido
        _token(rol="cfo"),  # firma válida, rol alterado: la base manda
        _token(sub="ceo"),  # firma válida, usuario e id no cuadran
        _token(sub="no.existe", uid=999),
        jwt.encode(
            {
                "sub": "cfo",
                "uid": 2,
                "rol": "cfo",
                "exp": int(time.time()) + 60,
                "aud": AUDIENCIA,
                "iss": EMISOR,
            },
            "secreto-falso-de-al-menos-treinta-y-dos-bytes",
            algorithm=ALGORITMO,
        ),
    ],
    ids=[
        "sin_token",
        "basura",
        "vencido",
        "rol_alterado",
        "usuario_alterado",
        "inexistente",
        "firma_falsa",
    ],
)
def test_sin_identidad_valida_no_se_ejecuta(servidor, token):
    r = correr(lambda: _crudo(servidor, "buscar_cliente", {"texto": "Constructora Norte"}, token))
    assert r["ok"] is False and r["codigo"] == "contexto_invalido"
    assert r["datos"] is None


def test_herramienta_sin_area_publicada_no_se_ofrece():
    from mcp.types import Tool

    from backend.mcp_servers.cliente import _como_herramienta

    assert _como_herramienta(Tool(name="x", input_schema={"type": "object"})) is None
    assert _como_herramienta(Tool(name="x", input_schema={"type": "object"}, meta={})) is None


def test_servidor_rechaza_herramienta_fuera_del_rol_aunque_el_host_la_envie(servidor):
    token = emitir_contexto(USUARIOS["vendedor"])
    r = correr(
        lambda: _crudo(servidor, "ver_cuenta_cliente", {"cliente": "Constructora Norte"}, token)
    )
    assert r["codigo"] == "no_disponible"


def test_cliente_erp_del_vendedor(servidor):
    async def prueba():
        async with Client(servidor) as c:
            v = ClienteERP(c, USUARIOS["vendedor"])
            propio = await v.llamar("buscar_cliente", {"texto": "constructora nrte"})
            ajeno = await v.llamar("buscar_cliente", {"texto": "Distribuidora del Golfo"})
            falso = await v.llamar("buscar_cliente", {"texto": "Aceros Inventados del Pacífico"})
            pago = await v.llamar("registrar_pago", {"factura": "X", "monto": 1, "referencia": "a"})
            return propio, ajeno, falso, pago

    propio, ajeno, falso, pago = correr(prueba)
    assert propio.ok and propio.datos["clave"]
    assert ajeno.codigo == falso.codigo == "no_encontrado"
    assert ajeno.mensaje.replace("Distribuidora del Golfo", "X") == falso.mensaje.replace(
        "Aceros Inventados del Pacífico", "X"
    )
    assert pago.codigo == "no_disponible"


def test_argumentos_invalidos_via_mcp(servidor):
    async def prueba():
        async with Client(servidor) as c:
            a = ClienteERP(c, USUARIOS["analista_finanzas"])
            return await a.llamar(
                "registrar_pago", {"factura": "FA-1", "monto": -3, "referencia": "abc"}
            )

    r = correr(prueba)
    assert not r.ok and r.codigo == "entrada_invalida"


def test_propuesta_de_transaccion_via_mcp(servidor, conn_admin):
    async def prueba():
        async with Client(servidor) as c:
            j = ClienteERP(c, USUARIOS["jefe_almacen"])
            return await j.llamar(
                "transferir_inventario",
                {
                    "producto": "VAR-038",
                    "cedis_origen": "SIL",
                    "cedis_destino": "MER",
                    "toneladas": 3,
                },
            )

    r = correr(prueba)
    assert r.ok, r
    estatus = conn_admin.execute(
        "SELECT estatus, usuario_id FROM erp.transacciones_pendientes WHERE id = %s",
        (r.datos["id"],),
    ).fetchone()
    assert estatus == ("pendiente", 6)


def test_reintenta_si_la_base_falla_de_forma_transitoria(conn_admin):
    url = _url_prueba(get_settings().app_database_url)
    intentos = {"n": 0}

    def conectar_inestable():
        intentos["n"] += 1
        if intentos["n"] == 1:
            raise psycopg.OperationalError("conexión rechazada (simulada)")
        return psycopg.connect(url)

    srv = crear_servidor(conectar_inestable)
    token = emitir_contexto(USUARIOS["coo"])
    r = correr(lambda: _crudo(srv, "buscar_cedis", {}, token))
    assert r["ok"] and intentos["n"] == 2


def test_base_caida_da_mensaje_generico(conn_admin):
    def sin_base():
        raise psycopg.OperationalError("password=secreto host=10.0.0.1")

    srv = crear_servidor(sin_base)
    r = correr(lambda: _crudo(srv, "buscar_cedis", {}, emitir_contexto(USUARIOS["coo"])))
    assert r["codigo"] == "error_interno"
    assert "secreto" not in r["mensaje"] and "10.0.0.1" not in r["mensaje"]
