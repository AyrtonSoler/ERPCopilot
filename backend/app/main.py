"""API del copiloto (FastAPI).

    uv run uvicorn backend.app.main:app --reload

Rutas: `/auth/*` (sesión de demo), `/chat` (SSE), `/erp/*` (pantallas y
tablero), `/transacciones/*` (aprobar o rechazar lo que propone el copiloto)
y `/salud`. El contrato está en docs/api.md y en `/openapi.json`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

import anyio
import psycopg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.limites import LimitadorTurnos
from backend.app.routes import auth, chat, erp, transacciones
from backend.config import get_settings, problemas_de_seguridad
from backend.copilot.orquestador import Copiloto
from backend.db.sesion import conectar_app
from backend.policy.access import cargar_politicas

log = logging.getLogger(__name__)


def validar_configuracion() -> None:
    """Advierte (desarrollo) o se niega a arrancar (producción) con secretos de demo."""
    s = get_settings()
    problemas = problemas_de_seguridad(s)
    if problemas and s.entorno == "produccion":
        raise RuntimeError("Configuración insegura para producción: " + "; ".join(problemas))
    for p in problemas:
        log.warning("configuración de demo: %s", p)


def crear_app(
    copiloto: Copiloto | None = None, conectar: Callable[[], psycopg.Connection] | None = None
) -> FastAPI:
    """Fábrica de la app; las pruebas inyectan un copiloto con LLM guionado."""
    conectar = conectar or conectar_app

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        validar_configuracion()
        app.state.conectar = conectar
        app.state.limitador = LimitadorTurnos(get_settings().chat_turnos_por_minuto)
        app.state.politicas = cargar_politicas()
        app.state.copiloto = copiloto or Copiloto(conectar=conectar)
        # Los modelos de los guardrails se cargan en segundo plano al arrancar.
        precarga = asyncio.create_task(anyio.to_thread.run_sync(app.state.copiloto.precargar))
        yield
        precarga.cancel()

    app = FastAPI(
        title="Acerta · ERP TYASA (demo)",
        version="0.9.0",
        description="Copiloto conversacional sobre un ERP simulado. **Datos sintéticos**: no "
        "representan cifras de TYASA.",
        lifespan=ciclo,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in get_settings().cors_origenes.split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(erp.router)
    app.include_router(transacciones.router)

    @app.get("/salud", tags=["salud"])
    async def salud() -> dict[str, str]:
        return {"estado": "ok", "perfil_llm": get_settings().llm_profile}

    return app


logging.basicConfig(level=logging.INFO)
app = crear_app()
