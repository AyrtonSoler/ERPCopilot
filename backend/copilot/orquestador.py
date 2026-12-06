"""Atención de un turno de chat de punta a punta.

`Copiloto.turno(usuario, mensaje, conversacion_id)` es un generador asíncrono
de eventos (backend/copilot/eventos.py). Lo consumen la API (SSE) y la CLI.

Por turno:
1. abre sesiones MCP con los servidores del ERP y de documentos y un
   `ClienteERP` para el usuario: la identidad viaja firmada y el LLM solo ve
   las herramientas de su rol;
2. corre el grafo (backend/copilot/graph.py) y reenvía sus eventos;
3. guarda el turno en el historial de la conversación (solo texto) y en la
   bitácora de auditoría, con tokens, costo y latencia.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import anyio
import psycopg
from mcp import Client
from mcp.server.mcpserver import MCPServer

from backend.copilot import audit, observabilidad, prompts
from backend.copilot.eventos import EventoError, EventoFin, UsoTurno
from backend.copilot.graph import Dependencias, construir_grafo
from backend.copilot.guardrails.entrada import obtener_detector
from backend.copilot.guardrails.salida import obtener_detector_pii
from backend.copilot.llm import EnrutadorLLM, LLMNoDisponible
from backend.db.sesion import conectar_app
from backend.mcp_servers.cliente import ClienteERP
from backend.mcp_servers.docs_server import crear_servidor_documentos
from backend.mcp_servers.erp_server import crear_servidor
from backend.policy.access import Politicas, Usuario, cargar_politicas
from backend.semantic.descubrimiento import catalogo_para

log = logging.getLogger(__name__)

MAX_MENSAJES_HISTORIAL = 12


@dataclass
class Conversacion:
    id: str
    usuario_id: int
    mensajes: list[dict[str, Any]] = field(default_factory=list)
    actualizada: float = field(default_factory=time.time)


def causa_raiz(e: BaseException) -> BaseException:
    """Las excepciones dentro de la sesión MCP llegan envueltas en grupos de anyio."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


def mensaje_de_error(e: BaseException) -> str:
    raiz = causa_raiz(e)
    if isinstance(raiz, LLMNoDisponible):
        log.error("turno sin modelo disponible: %s", raiz)
        if "sin credenciales" in str(raiz):
            return (
                "El copiloto no tiene credenciales del modelo. Configura ANTHROPIC_API_KEY en "
                ".env (o usa LLM_PROFILE=local con un modelo local)."
            )
        return "El servicio de lenguaje no está disponible en este momento; intenta de nuevo."
    log.error("error inesperado en el turno", exc_info=raiz)
    return "Ocurrió un error al procesar tu pregunta. Intenta de nuevo."


def sumar_usos(usos: list[dict[str, Any]]) -> UsoTurno:
    t = UsoTurno()
    for u in usos:
        t.llamadas_llm += 1
        t.tokens_entrada += u.get("tokens_entrada", 0)
        t.tokens_salida += u.get("tokens_salida", 0)
        t.tokens_cache_lectura += u.get("tokens_cache_lectura", 0)
        t.tokens_cache_escritura += u.get("tokens_cache_escritura", 0)
        t.costo_usd = round(t.costo_usd + u.get("costo_usd", 0.0), 6)
        if u.get("modelo") and u["modelo"] not in t.modelos:
            t.modelos.append(u["modelo"])
    return t


class Copiloto:
    """Estado de larga vida del backend: servidor MCP, enrutador LLM y conversaciones.

    Las conversaciones viven en memoria (demo de un solo proceso); cada una
    pertenece a un usuario y nadie más puede continuarla.
    """

    def __init__(
        self,
        llm: EnrutadorLLM | None = None,
        servidor: MCPServer | None = None,
        servidor_documentos: MCPServer | None = None,
        conectar: Callable[[], psycopg.Connection] = conectar_app,
        politicas: Politicas | None = None,
        max_pasos: int | None = None,
    ):
        from backend.config import get_settings

        self.llm = llm or EnrutadorLLM()
        self.conectar = conectar
        self.servidor = servidor or crear_servidor(conectar)
        self.servidor_documentos = servidor_documentos or crear_servidor_documentos(conectar)
        self.politicas = politicas or cargar_politicas()
        cfg = get_settings()
        self.max_pasos = max_pasos or cfg.max_pasos_turno
        self.guardrail_inyeccion = cfg.guardrail_inyeccion_modelo
        self.umbral_inyeccion = cfg.guardrail_inyeccion_umbral
        self.guardrail_pii = cfg.guardrail_pii
        self.conversaciones: dict[str, Conversacion] = {}
        self._corte: date | None = None

    # ----------------------------------------------------------------- apoyo
    def precargar(self) -> None:
        """Carga los modelos de los guardrails (clasificador de inyección y
        Presidio) para que el primer turno no espere. La API lo llama al arrancar."""
        obtener_detector(self.guardrail_inyeccion)
        obtener_detector_pii(self.guardrail_pii)

    def _fecha_corte(self) -> date:
        if self._corte is None:
            with self.conectar() as conn:
                self._corte = conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
        return self._corte

    def _conversacion(self, usuario: Usuario, conversacion_id: str | None) -> Conversacion:
        c = self.conversaciones.get(conversacion_id or "")
        if c is None or c.usuario_id != usuario.id:
            c = Conversacion(id=str(uuid.uuid4()), usuario_id=usuario.id)
            self.conversaciones[c.id] = c
        return c

    def _sistemas(self, usuario: Usuario) -> Callable[[str], str]:
        corte = self._fecha_corte()
        catalogo = catalogo_para(usuario, politicas=self.politicas)
        cache: dict[str, str] = {}

        def sistema(especialista: str) -> str:
            if especialista not in cache:
                cache[especialista] = prompts.sistema(
                    especialista, usuario, self.politicas, corte, catalogo
                )
            return cache[especialista]

        return sistema

    # ----------------------------------------------------------------- turno
    async def turno(
        self,
        usuario: Usuario,
        mensaje: str,
        conversacion_id: str | None = None,
        al_terminar: Callable[[dict[str, Any]], None] | None = None,
    ) -> AsyncIterator[Any]:
        inicio = time.perf_counter()
        conv = self._conversacion(usuario, conversacion_id)
        final: dict[str, Any] = {}
        error: str | None = None
        cola: asyncio.Queue[Any] = asyncio.Queue()
        fin_de_flujo = object()

        async def producir() -> None:
            """Corre el grafo en su propia tarea. Así el generador no cede
            control dentro de los task groups de la sesión MCP, que deben
            abrirse y cerrarse en la misma tarea."""
            nonlocal final, error
            try:
                sistema = await anyio.to_thread.run_sync(self._sistemas, usuario)
                detector = await anyio.to_thread.run_sync(
                    obtener_detector, self.guardrail_inyeccion
                )
                pii = await anyio.to_thread.run_sync(obtener_detector_pii, self.guardrail_pii)
                async with (
                    Client(self.servidor) as cliente_erp,
                    Client(self.servidor_documentos) as cliente_docs,
                ):
                    deps = Dependencias(
                        llm=self.llm,
                        erp=ClienteERP([cliente_erp, cliente_docs], usuario, self.politicas),
                        sistema=sistema,
                        max_pasos=self.max_pasos,
                        detector_inyeccion=detector,
                        umbral_inyeccion=self.umbral_inyeccion,
                        detector_pii=pii,
                    )
                    entrada = {
                        "mensaje": mensaje,
                        "historial": conv.mensajes[-MAX_MENSAJES_HISTORIAL:],
                    }
                    flujo = construir_grafo(deps).astream(entrada, stream_mode=["custom", "values"])
                    async for modo, dato in flujo:
                        if modo == "custom":
                            await cola.put(dato)
                        else:
                            final = dato
            except Exception as e:  # noqa: BLE001 - el usuario recibe un mensaje claro
                error = mensaje_de_error(e)
            finally:
                await cola.put(fin_de_flujo)

        tarea = asyncio.create_task(producir())
        try:
            while (evento := await cola.get()) is not fin_de_flujo:
                yield evento
        finally:
            if not tarea.done():  # el cliente se desconectó a media respuesta
                tarea.cancel()
        await tarea
        if error:
            yield EventoError(mensaje=error)

        respuesta = final.get("respuesta") or (error or "")
        uso = sumar_usos(final.get("usos", []))
        latencia = int((time.perf_counter() - inicio) * 1000)
        if respuesta and not error:
            conv.mensajes += [
                {"role": "user", "content": mensaje},
                {"role": "assistant", "content": respuesta},
            ]
            conv.actualizada = time.time()

        if al_terminar is not None:
            # Solo para la evaluación (eval/run_eval.py): el estado final del
            # grafo trae los resultados de herramientas, es decir, los datos que
            # llegaron al modelo, para detectar violaciones de permisos aunque
            # no aparezcan en la respuesta.
            al_terminar(final)
        decision = "error" if error else (final.get("bloqueo") or "respondida")
        await anyio.to_thread.run_sync(
            self._auditar, usuario, mensaje, conv.id, final, uso, latencia, decision, error
        )
        await anyio.to_thread.run_sync(
            observabilidad.exportar_turno,
            usuario, mensaje, conv.id, final, respuesta, latencia, decision, error,
        )  # fmt: skip
        yield EventoFin(
            conversacion_id=conv.id,
            respuesta=respuesta,
            pregunta=final.get("pregunta"),
            pasos=final.get("pasos", 0),
            latencia_ms=latencia,
            uso=uso,
            verificacion=final.get("verificacion", {}),
            guardrails=final.get("guardrails", []),
        )

    def _auditar(self, usuario, mensaje, conv_id, final, uso, latencia, decision, error) -> None:
        try:
            with self.conectar() as conn:
                audit.registrar_turno(
                    conn,
                    usuario,
                    entrada=mensaje,
                    conversacion_id=conv_id,
                    pregunta=final.get("pregunta"),
                    especialista=final.get("especialista"),
                    llamadas=final.get("llamadas", []),
                    uso=uso,
                    latencia_ms=latencia,
                    pasos=final.get("pasos", 0),
                    decision=decision,
                    justificacion=error or final.get("razon"),
                    verificacion=final.get("verificacion"),
                    guardrails=final.get("guardrails"),
                )
        except psycopg.Error:
            log.exception("no se pudo abrir conexión para auditar")
