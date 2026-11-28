"""Políticas de acceso por rol, área y alcance.

Este módulo es la **única fuente de verdad** sobre qué puede ver cada usuario.
El LLM nunca decide permisos: las herramientas y el compilador de consultas
llaman a estas funciones con la identidad que inyecta el host.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROLES_YAML = Path(__file__).with_name("roles.yaml")


class Nivel(StrEnum):
    """Nivel de acceso a un área (ver roles.yaml)."""

    TOTAL = "T"
    AGREGADO = "A"
    ALCANCE = "P"
    LIMITADO = "L"

    @property
    def ve_confidencial(self) -> bool:
        return self in (Nivel.TOTAL, Nivel.AGREGADO)

    @property
    def ve_entidades(self) -> bool:
        """¿Puede desglosar o filtrar por cliente, pedido, factura o proveedor?"""
        return self is not Nivel.AGREGADO


@dataclass(frozen=True)
class AccesoArea:
    nivel: Nivel
    transaccion: bool = False
    datos_personales: bool = False


@dataclass(frozen=True)
class Rol:
    clave: str
    nombre: str
    acceso: dict[str, AccesoArea]


@dataclass(frozen=True)
class Usuario:
    """Identidad del usuario que pregunta. La construye el host, nunca el LLM."""

    id: int
    username: str
    nombre: str
    rol: str
    area: str
    nivel: str
    alcance: dict[str, Any] = field(default_factory=dict)


class CodigoRechazo(StrEnum):
    NO_DISPONIBLE = "no_disponible"  # el paquete del área no está cargado para el rol
    CONFIDENCIAL = "confidencial"  # el dato es confidencial y el nivel no lo permite
    SOLO_AGREGADOS = "solo_agregados"  # el nivel A no permite desglose por entidad
    SIN_ALCANCE = "sin_alcance"  # no hay forma segura de aplicar el alcance del usuario


class PermisoDenegado(Exception):
    """Rechazo por permisos.

    `mensaje` se puede mostrar al usuario: explica el porqué sin revelar si un
    registro concreto existe. `detalle` es solo para la bitácora de auditoría.
    """

    def __init__(self, codigo: CodigoRechazo, mensaje: str, detalle: str = ""):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.detalle = detalle


@dataclass(frozen=True)
class Politicas:
    areas: dict[str, str]
    roles: dict[str, Rol]

    def rol(self, usuario: Usuario) -> Rol:
        try:
            return self.roles[usuario.rol]
        except KeyError as e:  # un rol desconocido no recibe nada (falla cerrada)
            raise PermisoDenegado(
                CodigoRechazo.NO_DISPONIBLE, "Tu rol no tiene acceso al copiloto.", usuario.rol
            ) from e

    def acceso(self, usuario: Usuario, area: str) -> AccesoArea | None:
        """Acceso del usuario a un área, o None si el paquete no se carga."""
        return self.rol(usuario).acceso.get(area)

    def areas_permitidas(self, usuario: Usuario) -> list[str]:
        return [a for a in self.areas if a in self.rol(usuario).acceso]

    def exigir_acceso(self, usuario: Usuario, area: str) -> AccesoArea:
        acceso = self.acceso(usuario, area)
        if acceso is None:
            raise PermisoDenegado(
                CodigoRechazo.NO_DISPONIBLE,
                f"La información de {self.areas.get(area, area)} no está disponible para tu rol "
                f"({self.rol(usuario).nombre}).",
                f"rol={usuario.rol} area={area}",
            )
        return acceso


def _cargar(ruta: Path) -> Politicas:
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    areas = dict(datos["areas"])
    roles = {}
    for clave, r in datos["roles"].items():
        acceso = {}
        for area, a in r["acceso"].items():
            if area not in areas:
                raise ValueError(f"roles.yaml: área desconocida {area!r} en el rol {clave!r}")
            acceso[area] = AccesoArea(
                nivel=Nivel(a["nivel"]),
                transaccion=bool(a.get("transaccion", False)),
                datos_personales=bool(a.get("datos_personales", False)),
            )
        roles[clave] = Rol(clave=clave, nombre=r["nombre"], acceso=acceso)
    return Politicas(areas=areas, roles=roles)


@lru_cache
def cargar_politicas(ruta: Path = ROLES_YAML) -> Politicas:
    return _cargar(ruta)


def cargar_usuario(conn, username: str) -> Usuario:
    """Lee un usuario activo de la base. Lanza LookupError si no existe."""
    fila = conn.execute(
        "SELECT id, username, nombre, rol, area, nivel, alcance FROM erp.usuarios "
        "WHERE username = %s AND activo",
        (username,),
    ).fetchone()
    if fila is None:
        raise LookupError(username)
    return Usuario(*fila[:6], alcance=fila[6] or {})
