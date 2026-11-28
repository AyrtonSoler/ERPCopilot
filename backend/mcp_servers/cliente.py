"""Cliente MCP del host: ofrece al LLM solo lo que el rol puede usar.

El orquestador (Fase 4) crea un `ClienteERP` por sesión de usuario. Este:
- lista las herramientas del servidor y conserva solo las que el rol puede
  usar según su `meta` (área, tipo, entidad) y la matriz de políticas;
- en cada llamada adjunta, en `_meta.contexto`, un JWT de vida corta con la
  identidad del usuario. El LLM nunca ve ni produce ese token;
- convierte la respuesta estructurada en `ResultadoHerramienta`.

Una herramienta que no está en la lista filtrada ni siquiera se envía al
servidor; y si se enviara, el servidor la rechaza igual (`invocar`).
"""

from __future__ import annotations

from typing import Any

from mcp import Client
from mcp.types import Tool

from backend.auth.tokens import emitir_contexto
from backend.mcp_servers.erp_server import LLAVE_CONTEXTO
from backend.policy.access import Politicas, Usuario, cargar_politicas
from backend.tools.base import (
    AREA_GENERAL,
    Herramienta,
    TipoHerramienta,
    motivo_no_permitida,
)
from backend.tools.ejecucion import ResultadoHerramienta


def _como_herramienta(t: Tool) -> Herramienta | None:
    """Reconstruye la descripción de permisos a partir del `meta` publicado.

    Sin `meta.area` no hay forma de decidir: la herramienta no se ofrece.
    """
    meta = t.meta or {}
    area = meta.get("area")
    if not area:
        return None
    return Herramienta(
        nombre=t.name,
        area=None if area == AREA_GENERAL else area,
        tipo=TipoHerramienta(meta.get("tipo", "lectura")),
        entidad=bool(meta.get("entidad", False)),
        fn=lambda *a, **k: None,
        descripcion=t.description or "",
    )


class ClienteERP:
    def __init__(self, cliente: Client, usuario: Usuario, politicas: Politicas | None = None):
        self._cliente = cliente
        self.usuario = usuario
        self._pol = politicas or cargar_politicas()
        self._permitidas: dict[str, Tool] | None = None

    async def herramientas(self) -> list[Tool]:
        """Herramientas que se registran en el LLM para este usuario."""
        if self._permitidas is None:
            todas = (await self._cliente.list_tools()).tools
            self._permitidas = {}
            for t in todas:
                h = _como_herramienta(t)
                if h is not None and motivo_no_permitida(h, self.usuario, self._pol) is None:
                    self._permitidas[t.name] = t
        return list(self._permitidas.values())

    async def llamar(self, nombre: str, argumentos: dict[str, Any]) -> ResultadoHerramienta:
        await self.herramientas()
        assert self._permitidas is not None
        if nombre not in self._permitidas:
            return ResultadoHerramienta(
                ok=False,
                herramienta=nombre,
                codigo="no_disponible",
                mensaje="Esa herramienta no está disponible para tu rol.",
            )
        r = await self._cliente.call_tool(
            nombre, argumentos, meta={LLAVE_CONTEXTO: emitir_contexto(self.usuario)}
        )
        if r.is_error or not r.structured_content:
            texto = " ".join(getattr(c, "text", "") for c in r.content)
            return ResultadoHerramienta(
                ok=False,
                herramienta=nombre,
                codigo="entrada_invalida" if r.is_error else "error_interno",
                mensaje=texto or "La herramienta no devolvió resultado.",
            )
        return ResultadoHerramienta.model_validate(r.structured_content)
