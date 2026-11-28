"""API del copiloto (FastAPI).

    uv run uvicorn backend.app.main:app --reload

Rutas: `/auth/*` (sesión de demo), `/chat` (SSE), `/erp/*` (pantallas y
tablero) y `/salud`. El contrato está en docs/api.md y en `/openapi.json`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.routes import auth, chat, erp
from backend.config import get_settings
from backend.copilot.orquestador import Copiloto
from backend.db.sesion import conectar_app
from backend.policy.access import cargar_politicas


def crear_app(
    copiloto: Copiloto | None = None, conectar: Callable[[], psycopg.Connection] | None = None
) -> FastAPI:
    """Fábrica de la app; las pruebas inyectan un copiloto con LLM guionado."""
    conectar = conectar or conectar_app

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        app.state.conectar = conectar
        app.state.politicas = cargar_politicas()
        app.state.copiloto = copiloto or Copiloto(conectar=conectar)
        yield

    app = FastAPI(
        title="Copiloto ERP TYASA (demo)",
        version="0.4.0",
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

    @app.get("/salud", tags=["salud"])
    async def salud() -> dict[str, str]:
        return {"estado": "ok", "perfil_llm": get_settings().llm_profile}

    return app


logging.basicConfig(level=logging.INFO)
app = crear_app()
