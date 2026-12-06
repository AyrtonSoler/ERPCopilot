"""Registro de herramientas del ERP y regla de qué rol puede usar cuál.

Cada herramienta es una función Python pura con entradas y salida Pydantic.
Recibe un `Contexto` con la conexión y el usuario que inyecta el host. Las
mismas funciones las exponen el servidor MCP (backend/mcp_servers) y las
pruebas, sin duplicar lógica.

Una herramienta se ofrece a un rol solo si:
- es genérica (sin área): consultar_metrica, describir_catalogo, navegar_a y
  las del tablero personal (agregar_al_tablero, quitar_del_tablero);
- o el rol tiene cargado el paquete de su área;
- y, si consulta entidades concretas, el nivel no es A (solo agregados);
- y, si es una transacción, el rol tiene permiso de transacción en el área.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import psycopg

from backend.policy.access import (
    AccesoArea,
    CodigoRechazo,
    PermisoDenegado,
    Politicas,
    Usuario,
    cargar_politicas,
)
from backend.policy.sensitivity import CatalogoCampos, cargar_catalogo_campos

AREA_GENERAL = "general"


class TipoHerramienta(StrEnum):
    LECTURA = "lectura"
    NAVEGACION = "navegacion"
    TRANSACCION = "transaccion"


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    area: str | None
    tipo: TipoHerramienta
    entidad: bool  # consulta registros concretos (cliente, pedido...)
    fn: Callable[..., Any]
    descripcion: str
    # Servidor MCP que la publica: "erp" (datos del ERP) o "documentos" (RAG).
    servidor: str = "erp"

    @property
    def meta(self) -> dict[str, Any]:
        """Metadatos que el servidor MCP publica con la herramienta.

        Las genéricas se publican con `area = "general"` (explícito): si el host
        recibe una herramienta sin área, la trata como no permitida.
        """
        return {"area": self.area or AREA_GENERAL, "tipo": self.tipo.value, "entidad": self.entidad}


REGISTRO: dict[str, Herramienta] = {}


def herramienta(
    nombre: str,
    *,
    area: str | None,
    tipo: TipoHerramienta = TipoHerramienta.LECTURA,
    entidad: bool = False,
    servidor: str = "erp",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorador que registra una herramienta. La docstring es su descripción."""

    def registrar(fn: Callable[..., Any]) -> Callable[..., Any]:
        if nombre in REGISTRO:
            raise ValueError(f"herramienta duplicada: {nombre}")
        REGISTRO[nombre] = Herramienta(
            nombre, area, tipo, entidad, fn, (fn.__doc__ or "").strip(), servidor
        )
        return fn

    return registrar


class NoEncontrado(Exception):
    """Nada que mostrar dentro del alcance. El mensaje es el mismo exista o no
    el registro, para no confirmar la existencia de datos ajenos."""

    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


class Aclaracion(Exception):
    """La entrada es ambigua: el usuario debe elegir entre candidatos."""

    def __init__(self, mensaje: str, candidatos: list[str]):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.candidatos = candidatos


@dataclass
class Contexto:
    """Lo que recibe cada herramienta. `usuario` lo pone el host, nunca el LLM."""

    conn: psycopg.Connection
    usuario: Usuario
    politicas: Politicas = field(default_factory=cargar_politicas)
    _campos: CatalogoCampos | None = None

    @property
    def campos(self) -> CatalogoCampos:
        if self._campos is None:
            with self.conn.transaction():
                self._campos = cargar_catalogo_campos(self.conn)
        return self._campos

    def acceso(self, area: str) -> AccesoArea:
        return self.politicas.exigir_acceso(self.usuario, area)


def motivo_no_permitida(h: Herramienta, usuario: Usuario, pol: Politicas) -> str | None:
    """None si el rol puede usar la herramienta; si no, el porqué (para el usuario)."""
    if h.area is None:
        return None
    acceso = pol.acceso(usuario, h.area)
    rol = pol.rol(usuario).nombre
    area_ui = pol.areas[h.area]
    if acceso is None:
        return f"La información de {area_ui} no está disponible para tu rol ({rol})."
    if h.entidad and not acceso.nivel.ve_entidades:
        return (
            f"Tu rol ({rol}) consulta {area_ui} solo en forma agregada; "
            "no puede ver registros individuales."
        )
    if h.tipo is TipoHerramienta.TRANSACCION and not acceso.transaccion:
        return f"Tu rol ({rol}) no puede proponer transacciones de {area_ui}."
    return None


def herramientas_para(usuario: Usuario, pol: Politicas | None = None) -> list[Herramienta]:
    """Herramientas que se registran para el usuario: lo que no está, no se invoca."""
    pol = pol or cargar_politicas()
    return [h for h in REGISTRO.values() if motivo_no_permitida(h, usuario, pol) is None]


def exigir_permitida(h: Herramienta, usuario: Usuario, pol: Politicas) -> None:
    motivo = motivo_no_permitida(h, usuario, pol)
    if motivo:
        raise PermisoDenegado(
            CodigoRechazo.NO_DISPONIBLE, motivo, f"herramienta={h.nombre} rol={usuario.rol}"
        )


def cargar_herramientas() -> dict[str, Herramienta]:
    """Importa los módulos que registran herramientas y regresa el registro."""
    from backend.packs.compras import tools as _c  # noqa: F401
    from backend.packs.finanzas import tools as _f  # noqa: F401
    from backend.packs.finanzas import transaction as _ft  # noqa: F401
    from backend.packs.operaciones import tools as _o  # noqa: F401
    from backend.packs.operaciones import transaction as _ot  # noqa: F401
    from backend.packs.produccion import tools as _p  # noqa: F401
    from backend.packs.ventas import tools as _v  # noqa: F401
    from backend.packs.ventas import transaction as _vt  # noqa: F401
    from backend.rag import tools as _rag  # noqa: F401
    from backend.tools import genericas as _g  # noqa: F401
    from backend.tools import tablero as _t  # noqa: F401

    return REGISTRO
