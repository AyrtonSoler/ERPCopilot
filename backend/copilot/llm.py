"""Capa LLM: enrutador de modelos con reintentos, circuit breaker y costo por llamada.

Se usa el SDK oficial de Anthropic para todos los destinos. Para el modo local
(Ollama o vLLM), el mismo cliente apunta su `base_url` al servidor local, que
expone la API de Messages. Hay un solo formato de mensajes y herramientas, y
no hace falta una capa de traducción entre proveedores.

Robustez, en tres niveles:

1. **Reintentos del SDK** (`max_reintentos` por destino). Reintentan con
   backoff exponencial y jitter ante conexión caída, 408, 409, 429 y 5xx, y
   respetan `retry-after`. También hay un timeout por destino.
2. **Circuit breaker propio por destino** (`Circuito`). Cuenta los fallos
   transitorios que sobreviven a los reintentos dentro de una ventana. Al
   llegar al umbral se *abre* y el destino se salta sin intentarlo. Pasado el
   enfriamiento queda *medio abierto* y deja pasar una sola llamada de prueba:
   si funciona se *cierra*, y si falla vuelve a abrirse.
3. **Cadena de destinos** por perfil (`config/models.yaml`). Si un destino
   falla o tiene el circuito abierto, se usa el siguiente (Sonnet → Haiku en la
   nube, nube → local en el híbrido). Solo se cambia de destino si **todavía
   no se transmitió texto** al usuario, para no mezclar dos respuestas.

Aparte, en los modelos que lo admiten se activan los *fallbacks por rechazo*
del lado del servidor (`fallbacks: "default"`). Si un clasificador de
seguridad declina, la API reintenta con el modelo recomendado.

Cada llamada devuelve su `Uso`: tokens de entrada, salida y caché, el costo
en USD según la tabla de precios, la latencia y el destino.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any, Literal

import anthropic
import yaml
from pydantic import BaseModel

from backend.config import get_settings

log = logging.getLogger(__name__)

RUTA_CONFIG = Path(__file__).resolve().parents[2] / "config" / "models.yaml"
BETA_FALLBACKS = "server-side-fallback-2026-07-01"
Uso_ = Literal["principal", "rapido", "juez"]

# Errores que justifican probar otro destino (el SDK ya reintentó).
TRANSITORIOS: tuple[type[Exception], ...] = (
    anthropic.APIConnectionError,  # incluye APITimeoutError
    anthropic.RateLimitError,
    anthropic.InternalServerError,
)


def es_transitorio(e: Exception) -> bool:
    if isinstance(e, TRANSITORIOS):
        return True
    return isinstance(e, anthropic.APIStatusError) and e.status_code >= 500


# --------------------------------------------------------------------------- #
# Circuit breaker
# --------------------------------------------------------------------------- #


class EstadoCircuito(StrEnum):
    CERRADO = "cerrado"
    ABIERTO = "abierto"
    MEDIO_ABIERTO = "medio_abierto"


@dataclass
class Circuito:
    """Circuit breaker de un destino.

    - cerrado: pasan todas las llamadas; se cuentan los fallos en `ventana_s`.
    - abierto: no pasa ninguna hasta que transcurre `enfriamiento_s`.
    - medio_abierto: pasa una sola llamada de prueba; su resultado decide.
    """

    nombre: str
    umbral_fallos: int = 3
    ventana_s: float = 60.0
    enfriamiento_s: float = 30.0
    reloj: Callable[[], float] = time.monotonic
    estado: EstadoCircuito = EstadoCircuito.CERRADO
    _fallos: deque[float] = field(default_factory=deque)
    _abierto_desde: float = 0.0
    _prueba_en_curso: bool = False

    def permite(self) -> bool:
        ahora = self.reloj()
        if self.estado is EstadoCircuito.ABIERTO:
            if ahora - self._abierto_desde < self.enfriamiento_s:
                return False
            self.estado = EstadoCircuito.MEDIO_ABIERTO
            self._prueba_en_curso = False
            log.info("circuito %s: medio abierto", self.nombre)
        if self.estado is EstadoCircuito.MEDIO_ABIERTO:
            if self._prueba_en_curso:
                return False
            self._prueba_en_curso = True
        return True

    def exito(self) -> None:
        if self.estado is not EstadoCircuito.CERRADO:
            log.info("circuito %s: cerrado", self.nombre)
        self.estado = EstadoCircuito.CERRADO
        self._fallos.clear()
        self._prueba_en_curso = False

    def fallo(self) -> None:
        ahora = self.reloj()
        if self.estado is EstadoCircuito.MEDIO_ABIERTO:
            self._abrir(ahora)
            return
        self._fallos.append(ahora)
        while self._fallos and ahora - self._fallos[0] > self.ventana_s:
            self._fallos.popleft()
        if len(self._fallos) >= self.umbral_fallos:
            self._abrir(ahora)

    def _abrir(self, ahora: float) -> None:
        self.estado = EstadoCircuito.ABIERTO
        self._abierto_desde = ahora
        self._fallos.clear()
        self._prueba_en_curso = False
        log.warning("circuito %s: abierto por %ss", self.nombre, self.enfriamiento_s)


# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #


class Destino(BaseModel):
    nombre: str
    proveedor: Literal["anthropic", "local"]
    modelo: str
    esfuerzo: str | None = None
    timeout_s: float = 60
    max_reintentos: int = 2
    max_tokens: int = 8000
    fallbacks_rechazo: str | None = None
    flujo_ansioso_herramientas: bool = False
    salida_estructurada: bool = False
    base_url_env: str | None = None
    api_key: str | None = None
    # Modelos locales con razonamiento (qwen3) piensan por omisión si la petición
    # no dice nada. Con presupuestos cortos (300 tokens del supervisor) el
    # razonamiento se come la salida: `sin_pensamiento` manda thinking=disabled.
    sin_pensamiento: bool = False


class Precio(BaseModel):
    entrada: float
    salida: float
    cache_escritura: float = 0.0
    cache_lectura: float = 0.0


class ConfigModelos(BaseModel):
    destinos: dict[str, Destino]
    perfiles: dict[str, dict[str, list[str]]]
    circuito: dict[str, float]
    precios: dict[str, Precio]


@cache
def cargar_config(ruta: Path = RUTA_CONFIG) -> ConfigModelos:
    crudo = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    crudo["destinos"] = {n: {"nombre": n, **d} for n, d in crudo["destinos"].items()}
    cfg = ConfigModelos.model_validate(crudo)
    for perfil, usos in cfg.perfiles.items():
        for uso, cadena in usos.items():
            faltan = set(cadena) - set(cfg.destinos)
            if faltan:
                raise ValueError(f"perfil {perfil}.{uso}: destinos desconocidos {faltan}")
    return cfg


# --------------------------------------------------------------------------- #
# Resultado de una llamada
# --------------------------------------------------------------------------- #


class Uso(BaseModel):
    destino: str
    modelo: str
    tokens_entrada: int = 0
    tokens_salida: int = 0
    tokens_cache_lectura: int = 0
    tokens_cache_escritura: int = 0
    costo_usd: float = 0.0
    latencia_ms: int = 0


def calcular_costo(uso: Uso, precios: dict[str, Precio]) -> float:
    p = precios.get(uso.modelo)
    if p is None:
        return 0.0  # local o modelo sin precio: el costo es de infraestructura
    return round(
        (
            uso.tokens_entrada * p.entrada
            + uso.tokens_salida * p.salida
            + uso.tokens_cache_escritura * p.cache_escritura
            + uso.tokens_cache_lectura * p.cache_lectura
        )
        / 1_000_000,
        6,
    )


@dataclass
class Respuesta:
    """Respuesta normalizada.

    `bloques` es una vista simple (texto y tool_use como dicts) para el
    orquestador. `contenido` es el contenido tal como lo devolvió la API y se
    reenvía sin cambios en la siguiente llamada del ciclo de herramientas,
    junto con los bloques de razonamiento.
    """

    bloques: list[dict[str, Any]]
    contenido: list[Any]
    stop_reason: str | None
    uso: Uso

    @property
    def texto(self) -> str:
        return "".join(b["text"] for b in self.bloques if b["type"] == "text")

    @property
    def herramientas(self) -> list[dict[str, Any]]:
        return [b for b in self.bloques if b["type"] == "tool_use"]


class LLMNoDisponible(Exception):
    """Ningún destino de la cadena pudo responder."""


class SinCredenciales(Exception):
    """El destino no tiene credenciales válidas; se salta sin contarlo como falla."""


AlTexto = Callable[[str], Awaitable[None]]


# --------------------------------------------------------------------------- #
# Enrutador
# --------------------------------------------------------------------------- #


def esquema_estricto(esquema: dict[str, Any]) -> dict[str, Any]:
    """Copia del esquema JSON con `additionalProperties: false` en cada objeto.

    La salida estructurada de la API lo exige en todos los objetos, incluidos los
    anidados en `$defs`; los modelos Pydantic sin `extra="forbid"` no lo emiten.
    """

    def visitar(x: Any) -> Any:
        if isinstance(x, dict):
            y = {k: visitar(v) for k, v in x.items()}
            if y.get("type") == "object" and "additionalProperties" not in y:
                y["additionalProperties"] = False
            return y
        if isinstance(x, list):
            return [visitar(v) for v in x]
        return x

    return visitar(esquema)


class EnrutadorLLM:
    """Punto único de acceso a modelos para el orquestador."""

    def __init__(
        self,
        perfil: str | None = None,
        config: ConfigModelos | None = None,
        clientes: dict[str, Any] | None = None,
        reloj: Callable[[], float] = time.monotonic,
    ):
        self.config = config or cargar_config()
        self.perfil = perfil or get_settings().llm_profile
        if self.perfil not in self.config.perfiles:
            raise ValueError(f"perfil LLM desconocido: {self.perfil}")
        c = self.config.circuito
        self.circuitos = {
            n: Circuito(
                n,
                umbral_fallos=int(c.get("umbral_fallos", 3)),
                ventana_s=c.get("ventana_s", 60),
                enfriamiento_s=c.get("enfriamiento_s", 30),
                reloj=reloj,
            )
            for n in self.config.destinos
        }
        self._clientes: dict[str, Any] = dict(clientes or {})

    def cadena(self, uso: Uso_) -> list[Destino]:
        return [self.config.destinos[n] for n in self.config.perfiles[self.perfil][uso]]

    def _cliente(self, d: Destino) -> Any:
        if d.nombre not in self._clientes:
            kwargs: dict[str, Any] = {"timeout": d.timeout_s, "max_retries": d.max_reintentos}
            if d.proveedor == "anthropic" and get_settings().anthropic_api_key:
                kwargs["api_key"] = get_settings().anthropic_api_key
            if d.proveedor == "local":
                kwargs["base_url"] = os.environ.get(d.base_url_env or "", "http://localhost:11434")
                kwargs["api_key"] = d.api_key or "local"
            self._clientes[d.nombre] = anthropic.AsyncAnthropic(**kwargs)
        return self._clientes[d.nombre]

    def _parametros(
        self,
        d: Destino,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_tokens: int | None,
        esfuerzo: str | None,
        esquema: dict[str, Any] | None,
        sin_herramientas: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        """Arma la petición según lo que admite el destino. Regresa (params, usa_beta)."""
        p: dict[str, Any] = {
            "model": d.modelo,
            "max_tokens": max_tokens or d.max_tokens,
            "system": system,
            "messages": messages,
        }
        if d.proveedor == "anthropic":
            # Caché automática del prefijo estable (herramientas + sistema).
            p["cache_control"] = {"type": "ephemeral"}
            oc: dict[str, Any] = {}
            if esfuerzo or d.esfuerzo:
                oc["effort"] = esfuerzo or d.esfuerzo
            if esquema and d.salida_estructurada:
                oc["format"] = {"type": "json_schema", "schema": esquema_estricto(esquema)}
            if oc:
                p["output_config"] = oc
        if tools:
            p["tools"] = [
                {**t, "eager_input_streaming": True} if d.flujo_ansioso_herramientas else t
                for t in tools
            ]
            if sin_herramientas:
                # El historial trae tool_use: las definiciones deben ir, pero ya
                # no se permite llamar ninguna (límite de pasos alcanzado).
                p["tool_choice"] = {"type": "none"}
        if d.proveedor == "local" and d.sin_pensamiento:
            p["thinking"] = {"type": "disabled"}
        usa_beta = bool(d.fallbacks_rechazo)
        if usa_beta:
            p["betas"] = [BETA_FALLBACKS]
            p["fallbacks"] = d.fallbacks_rechazo
        return p, usa_beta

    async def completar(
        self,
        uso: Uso_,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        esfuerzo: str | None = None,
        esquema: dict[str, Any] | None = None,
        sin_herramientas: bool = False,
        al_texto: AlTexto | None = None,
    ) -> Respuesta:
        """Una llamada al modelo (siempre en streaming), recorriendo la cadena de destinos."""
        errores: list[str] = []
        for d in self.cadena(uso):
            circuito = self.circuitos[d.nombre]
            if not circuito.permite():
                errores.append(f"{d.nombre}: circuito abierto")
                continue
            emitido = False

            async def emitir(texto: str) -> None:
                nonlocal emitido
                emitido = True
                if al_texto is not None:
                    await al_texto(texto)

            try:
                r = await self._llamar(
                    d,
                    system=system,
                    messages=messages,
                    tools=tools,
                    max_tokens=max_tokens,
                    esfuerzo=esfuerzo,
                    esquema=esquema,
                    sin_herramientas=sin_herramientas,
                    al_texto=emitir,
                )
            except (SinCredenciales, anthropic.AuthenticationError):
                errores.append(f"{d.nombre}: sin credenciales")
                log.error("destino %s sin credenciales válidas", d.nombre)
                continue
            except Exception as e:
                if not es_transitorio(e):
                    circuito.exito()  # el destino respondió; el error es de la petición
                    raise
                circuito.fallo()
                errores.append(f"{d.nombre}: {type(e).__name__}")
                log.warning("destino %s falló (%s)", d.nombre, type(e).__name__)
                if emitido:
                    raise LLMNoDisponible(
                        "Se interrumpió la respuesta del modelo; intenta de nuevo."
                    ) from e
                continue
            circuito.exito()
            return r
        raise LLMNoDisponible("Ningún modelo disponible: " + "; ".join(errores))

    async def _llamar(
        self, d: Destino, *, al_texto: AlTexto, esquema: dict[str, Any] | None, **kw: Any
    ) -> Respuesta:
        params, usa_beta = self._parametros(d, esquema=esquema, **kw)
        if esquema and not d.salida_estructurada:
            # Destino sin salida estructurada (decodificación restringida): el
            # contrato va en el sistema. Sin el esquema el modelo adivina los
            # nombres de los campos y la validación Pydantic falla.
            params["system"] += (
                "\n\nResponde únicamente con un objeto JSON válido, sin texto ni bloques de "
                "código alrededor, que cumpla este esquema JSON:\n"
                + json.dumps(esquema_estricto(esquema), ensure_ascii=False)
            )
        cliente = self._cliente(d)
        api = cliente.beta.messages if usa_beta else cliente.messages
        inicio = time.perf_counter()
        for intento in range(3):
            try:
                async with api.stream(**params) as stream:
                    async for evento in stream:
                        if evento.type == "text" and not esquema:
                            await al_texto(evento.text)
                    final = await stream.get_final_message()
                break
            except TypeError as e:
                # El SDK no encontró API key, token ni perfil de credenciales.
                if "authentication" in str(e):
                    raise SinCredenciales(str(e)) from e
                raise
            except ValueError:
                # JSON de herramienta imposible de interpretar (flujo ansioso):
                # se repite la vuelta, acotado.
                if intento == 2:
                    raise
        latencia = int((time.perf_counter() - inicio) * 1000)
        u = final.usage
        uso = Uso(
            destino=d.nombre,
            modelo=getattr(final, "model", None) or d.modelo,
            tokens_entrada=u.input_tokens or 0,
            tokens_salida=u.output_tokens or 0,
            tokens_cache_lectura=getattr(u, "cache_read_input_tokens", 0) or 0,
            tokens_cache_escritura=getattr(u, "cache_creation_input_tokens", 0) or 0,
            latencia_ms=latencia,
        )
        uso.costo_usd = calcular_costo(uso, self.config.precios)
        bloques: list[dict[str, Any]] = []
        for b in final.content:
            if b.type == "text":
                bloques.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                bloques.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return Respuesta(
            bloques=bloques, contenido=list(final.content), stop_reason=final.stop_reason, uso=uso
        )
