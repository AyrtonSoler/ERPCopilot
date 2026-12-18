"""Enrutador LLM: circuit breaker, cadena de destinos, parámetros y costo.

Se usan clientes falsos con la misma forma que el SDK (`messages.stream`), de
modo que no se llama a ningún modelo.
"""

from __future__ import annotations

from types import SimpleNamespace

import anthropic
import anyio
import httpx2
import pytest

from backend.copilot.llm import (
    BETA_FALLBACKS,
    Circuito,
    EnrutadorLLM,
    EstadoCircuito,
    LLMNoDisponible,
    Uso,
    calcular_costo,
    cargar_config,
    esquema_estricto,
)

PETICION = httpx2.Request("POST", "https://api.example.invalid/v1/messages")


def conexion_caida():
    return anthropic.APIConnectionError(request=PETICION)


def peticion_mala():
    return anthropic.BadRequestError(
        "mala", response=httpx2.Response(400, request=PETICION), body=None
    )


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


# --------------------------------------------------------------------------- #
# Circuit breaker
# --------------------------------------------------------------------------- #


def test_circuito_abre_tras_umbral_y_se_recupera():
    r = Reloj()
    c = Circuito("x", umbral_fallos=3, ventana_s=60, enfriamiento_s=30, reloj=r)
    for _ in range(2):
        c.fallo()
    assert c.estado is EstadoCircuito.CERRADO and c.permite()
    c.fallo()
    assert c.estado is EstadoCircuito.ABIERTO and not c.permite()
    r.t = 29
    assert not c.permite()
    r.t = 31  # pasa el enfriamiento: una sola llamada de prueba
    assert c.permite() and c.estado is EstadoCircuito.MEDIO_ABIERTO
    assert not c.permite()
    c.exito()
    assert c.estado is EstadoCircuito.CERRADO and c.permite()


def test_circuito_medio_abierto_que_falla_vuelve_a_abrir():
    r = Reloj()
    c = Circuito("x", umbral_fallos=1, enfriamiento_s=10, reloj=r)
    c.fallo()
    r.t = 11
    assert c.permite()
    c.fallo()
    assert c.estado is EstadoCircuito.ABIERTO and not c.permite()


def test_fallos_fuera_de_la_ventana_no_cuentan():
    r = Reloj()
    c = Circuito("x", umbral_fallos=3, ventana_s=60, reloj=r)
    c.fallo()
    r.t = 30
    c.fallo()
    r.t = 100  # el primero ya salió de la ventana
    c.fallo()
    assert c.estado is EstadoCircuito.CERRADO


# --------------------------------------------------------------------------- #
# Enrutador con clientes falsos
# --------------------------------------------------------------------------- #


class FlujoFalso:
    def __init__(self, textos, error=None, error_tras=0, modelo="claude-sonnet-5-5"):
        self.textos, self.error, self.error_tras, self.modelo = textos, error, error_tras, modelo

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        return self._eventos()

    async def _eventos(self):
        for i, t in enumerate(self.textos):
            if self.error and i == self.error_tras:
                raise self.error
            yield SimpleNamespace(type="text", text=t)
        if self.error and self.error_tras >= len(self.textos):
            raise self.error

    async def get_final_message(self):
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="".join(self.textos))],
            stop_reason="end_turn",
            model=self.modelo,
            usage=SimpleNamespace(
                input_tokens=1000,
                output_tokens=200,
                cache_read_input_tokens=500,
                cache_creation_input_tokens=0,
            ),
        )


class ClienteFalso:
    def __init__(self, *flujos):
        self.flujos = list(flujos)
        self.peticiones: list[dict] = []
        api = SimpleNamespace(stream=self._stream)
        self.messages = api
        self.beta = SimpleNamespace(messages=api)

    def _stream(self, **params):
        self.peticiones.append(params)
        return self.flujos.pop(0)


def _enrutador(perfil="cloud", **clientes):
    return EnrutadorLLM(perfil=perfil, clientes=clientes, reloj=Reloj())


def _completar(enr, uso="principal", **kw):
    textos: list[str] = []

    async def al_texto(t):
        textos.append(t)

    async def correr():
        return await enr.completar(
            uso, system="s", messages=[{"role": "user", "content": "x"}], al_texto=al_texto, **kw
        )

    return anyio.run(correr), textos


def test_respuesta_normal_y_parametros_de_anthropic():
    sonnet = ClienteFalso(FlujoFalso(["Hola", " mundo"]))
    r, textos = _completar(_enrutador(sonnet=sonnet), tools=[{"name": "t", "input_schema": {}}])
    assert r.texto == "Hola mundo" and textos == ["Hola", " mundo"]
    p = sonnet.peticiones[0]
    assert p["model"] == "claude-sonnet-5-5"
    assert p["output_config"] == {"effort": "medium"}
    assert p["cache_control"] == {"type": "ephemeral"}
    assert p["betas"] == [BETA_FALLBACKS] and p["fallbacks"] == "default"
    assert p["tools"][0]["eager_input_streaming"] is True
    assert "thinking" not in p and "tool_choice" not in p
    assert r.uso.destino == "sonnet" and r.uso.costo_usd > 0


def test_sin_herramientas_usa_tool_choice_none():
    sonnet = ClienteFalso(FlujoFalso(["fin"]))
    _completar(
        _enrutador(sonnet=sonnet), tools=[{"name": "t", "input_schema": {}}], sin_herramientas=True
    )
    assert sonnet.peticiones[0]["tool_choice"] == {"type": "none"}


def test_falla_transitoria_pasa_al_siguiente_destino():
    sonnet = ClienteFalso(FlujoFalso([], error=conexion_caida()))
    haiku = ClienteFalso(FlujoFalso(["respaldo"], modelo="claude-haiku-5-5"))
    enr = _enrutador(sonnet=sonnet, haiku=haiku)
    r, _ = _completar(enr)
    assert r.texto == "respaldo" and r.uso.destino == "haiku"
    assert enr.circuitos["sonnet"]._fallos  # el fallo quedó contado


def test_circuito_abierto_salta_el_destino_sin_llamarlo():
    sonnet = ClienteFalso()
    haiku = ClienteFalso(FlujoFalso(["ok"], modelo="claude-haiku-5-5"))
    enr = _enrutador(sonnet=sonnet, haiku=haiku)
    for _ in range(3):
        enr.circuitos["sonnet"].fallo()
    r, _ = _completar(enr)
    assert r.uso.destino == "haiku" and sonnet.peticiones == []


def test_no_cambia_de_modelo_si_ya_transmitio_texto():
    sonnet = ClienteFalso(FlujoFalso(["parte 1", "parte 2"], error=conexion_caida(), error_tras=1))
    haiku = ClienteFalso(FlujoFalso(["otra respuesta"]))
    with pytest.raises(LLMNoDisponible, match="interrumpió"):
        _completar(_enrutador(sonnet=sonnet, haiku=haiku))
    assert haiku.peticiones == []


def test_error_de_peticion_no_se_reintenta_ni_abre_circuito():
    sonnet = ClienteFalso(FlujoFalso([], error=peticion_mala()))
    haiku = ClienteFalso(FlujoFalso(["no"]))
    enr = _enrutador(sonnet=sonnet, haiku=haiku)
    with pytest.raises(anthropic.BadRequestError):
        _completar(enr)
    assert haiku.peticiones == [] and enr.circuitos["sonnet"].estado is EstadoCircuito.CERRADO


def test_todos_fallan():
    enr = _enrutador(
        sonnet=ClienteFalso(FlujoFalso([], error=conexion_caida())),
        haiku=ClienteFalso(FlujoFalso([], error=conexion_caida())),
    )
    with pytest.raises(LLMNoDisponible, match="sonnet.*haiku"):
        _completar(enr)


def test_destino_local_no_manda_parametros_exclusivos_de_anthropic():
    local = ClienteFalso(FlujoFalso(['{"tipo": "analitica", "razon": "x"}'], modelo="qwen3:14b"))
    r, textos = _completar(
        _enrutador("local", local=local), uso="rapido", esquema={"type": "object"}
    )
    p = local.peticiones[0]
    assert not {"cache_control", "output_config", "betas", "fallbacks"} & set(p)
    assert "JSON" in p["system"]
    assert textos == []  # la salida estructurada no se transmite como texto
    assert r.uso.costo_usd == 0.0
    # config/models.yaml apaga el razonamiento de qwen3 (ver docs/writeups/cloud-vs-local).
    assert p["thinking"] == {"type": "disabled"}


def test_destino_local_recibe_el_esquema_en_el_sistema():
    esquema = {
        "type": "object",
        "properties": {"tipo": {"type": "string"}, "razon": {"type": "string"}},
        "required": ["tipo", "razon"],
    }
    local = ClienteFalso(FlujoFalso(['{"tipo": "analitica", "razon": "x"}'], modelo="qwen3:14b"))
    _completar(_enrutador("local", local=local), uso="rapido", esquema=esquema)
    sistema = local.peticiones[0]["system"]
    assert '"razon"' in sistema and '"required"' in sistema


def test_destino_local_sin_bandera_deja_el_razonamiento_al_servidor():
    cfg = cargar_config().model_copy(deep=True)  # la config real está en caché: no mutarla
    cfg.destinos["local"].sin_pensamiento = False
    local = ClienteFalso(FlujoFalso(["ok"], modelo="qwen3:14b"))
    enr = EnrutadorLLM(perfil="local", config=cfg, clientes={"local": local}, reloj=Reloj())
    _completar(enr, uso="rapido")
    assert "thinking" not in local.peticiones[0]


def test_hibrido_cae_a_local_si_la_nube_no_responde():
    sonnet = ClienteFalso(FlujoFalso([], error=conexion_caida()))
    local = ClienteFalso(FlujoFalso(["local"], modelo="qwen3:14b"))
    r, _ = _completar(_enrutador("hybrid", sonnet=sonnet, local=local))
    assert r.uso.destino == "local"


def test_costo_por_tokens():
    precios = cargar_config().precios
    u = Uso(
        destino="sonnet",
        modelo="claude-sonnet-5-5",
        tokens_entrada=1_000_000,
        tokens_salida=100_000,
        tokens_cache_lectura=1_000_000,
    )
    assert calcular_costo(u, precios) == pytest.approx(2.0 + 1.0 + 0.10)
    assert calcular_costo(Uso(destino="l", modelo="desconocido", tokens_entrada=10), precios) == 0


def test_config_valida_perfiles():
    cfg = cargar_config()
    assert set(cfg.perfiles) == {"cloud", "local", "hybrid"}
    assert cfg.perfiles["cloud"]["principal"][0] == "sonnet"
    with pytest.raises(ValueError):
        EnrutadorLLM(perfil="inexistente")


def test_esquema_estricto_cierra_objetos_anidados():
    esquema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"$ref": "#/$defs/A"}}},
        "$defs": {"A": {"type": "object", "properties": {"x": {"type": "string"}}}},
    }
    e = esquema_estricto(esquema)
    assert e["additionalProperties"] is False
    assert e["$defs"]["A"]["additionalProperties"] is False
    assert "additionalProperties" not in esquema  # no modifica el original
