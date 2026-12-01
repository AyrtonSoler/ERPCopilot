"""Autenticación de la demo: selector de usuario y sesión firmada.

No hay contraseñas: la demo permite elegir uno de los 9 usuarios marcados
`es_demo`. Lo importante es lo que pasa después: la API identifica al usuario
**solo** por el token de sesión, vuelve a cargarlo de la base en cada petición
y de ahí sale la identidad que viaja firmada a las herramientas. El LLM nunca
la ve ni puede cambiarla.
"""

from __future__ import annotations

from typing import Annotated

import anyio
from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel

from backend.auth.tokens import ContextoInvalido, emitir_sesion, verificar_sesion
from backend.policy.access import Politicas, Usuario, cargar_usuario


class UsuarioDemo(BaseModel):
    username: str
    nombre: str
    rol: str
    rol_nombre: str
    area: str


class PerfilUsuario(UsuarioDemo):
    accesos: dict[str, dict[str, object]]
    alcance: dict[str, object]


class SolicitudLogin(BaseModel):
    username: str


class Sesion(BaseModel):
    token: str
    tipo: str = "bearer"
    expira_en_s: int
    usuario: PerfilUsuario


def perfil(usuario: Usuario, pol: Politicas) -> PerfilUsuario:
    rol = pol.rol(usuario)
    return PerfilUsuario(
        username=usuario.username,
        nombre=usuario.nombre,
        rol=usuario.rol,
        rol_nombre=rol.nombre,
        area=usuario.area,
        accesos={
            a: {
                "nivel": acc.nivel.value,
                "transaccion": acc.transaccion,
                "datos_personales": acc.datos_personales,
            }
            for a, acc in rol.acceso.items()
        },
        alcance=dict(usuario.alcance or {}),
    )


def usuarios_demo(conectar, pol: Politicas) -> list[UsuarioDemo]:
    with conectar() as conn:
        filas = conn.execute(
            "SELECT username, nombre, rol, area FROM erp.usuarios "
            "WHERE es_demo AND activo ORDER BY id"
        ).fetchall()
    return [
        UsuarioDemo(username=u, nombre=n, rol=r, rol_nombre=pol.roles[r].nombre, area=a)
        for u, n, r, a in filas
        if r in pol.roles
    ]


def iniciar_sesion(conectar, pol: Politicas, username: str, ttl_s: int) -> Sesion:
    with conectar() as conn:
        es_demo = conn.execute(
            "SELECT es_demo FROM erp.usuarios WHERE username = %s AND activo", (username,)
        ).fetchone()
        if not es_demo or not es_demo[0]:
            raise LookupError(username)
        with conn.transaction():
            usuario = cargar_usuario(conn, username)
    pol.rol(usuario)
    return Sesion(
        token=emitir_sesion(usuario, ttl_s), expira_en_s=ttl_s, usuario=perfil(usuario, pol)
    )


def _cargar(conectar, claims) -> Usuario:
    with conectar() as conn, conn.transaction():
        usuario = cargar_usuario(conn, claims["sub"])
    if usuario.id != claims["uid"] or usuario.rol != claims["rol"]:
        raise LookupError("la sesión no corresponde al usuario vigente")
    return usuario


async def usuario_actual(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> Usuario:
    """Dependencia de FastAPI: el usuario de la sesión, recargado de la base."""
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    try:
        claims = verificar_sesion(token)
        return await anyio.to_thread.run_sync(_cargar, request.app.state.conectar, claims)
    except (ContextoInvalido, LookupError) as e:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Sesión inválida o vencida.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


UsuarioActual = Annotated[Usuario, Depends(usuario_actual)]
