"""`POST /chat`: un turno del copiloto transmitido como Server-Sent Events."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.app.auth import UsuarioActual
from backend.app.limites import revisar_limites
from backend.config import get_settings

router = APIRouter(tags=["chat"])


class SolicitudChat(BaseModel):
    mensaje: str = Field(max_length=8000)
    conversacion_id: str | None = Field(
        default=None, description="Para continuar una conversación; se omite en la primera."
    )


def formato_sse(evento) -> str:
    datos = evento.model_dump_json(exclude={"tipo"})
    return f"event: {evento.tipo}\ndata: {datos}\n\n"


@router.post(
    "/chat",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": "Eventos del turno (ver backend/copilot/eventos.py).",
        },
        429: {
            "description": "Límite de turnos por minuto o presupuesto diario agotado "
            "(`codigo`: limite_turnos | presupuesto_agotado; cabecera Retry-After)."
        },
    },
)
async def chat(datos: SolicitudChat, usuario: UsuarioActual, request: Request):
    """Envía un mensaje y recibe la respuesta en streaming: `ruta`, `herramienta`,
    `tabla`, `grafica`, `enlace`, `transaccion`, `aclaracion`, `token`, `error`
    y, al final, `fin` con uso de tokens, costo y verificación."""
    copiloto = request.app.state.copiloto
    # Antes de abrir el stream, para poder responder 429 con un estado HTTP real.
    await anyio.to_thread.run_sync(
        revisar_limites,
        request.app.state.limitador,
        get_settings().chat_presupuesto_diario_usd,
        usuario,
        request.app.state.conectar,
    )

    async def eventos() -> AsyncIterator[str]:
        async for ev in copiloto.turno(usuario, datos.mensaje, datos.conversacion_id):
            yield formato_sse(ev)

    return StreamingResponse(
        eventos(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def leer_sse(texto: str) -> list[dict]:
    """Interpreta un flujo SSE completo (pruebas y CLI)."""
    eventos = []
    for bloque in texto.strip().split("\n\n"):
        tipo, datos = None, None
        for linea in bloque.splitlines():
            if linea.startswith("event: "):
                tipo = linea[7:]
            elif linea.startswith("data: "):
                datos = json.loads(linea[6:])
        if tipo:
            eventos.append({"tipo": tipo, **(datos or {})})
    return eventos
