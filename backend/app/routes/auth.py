"""Rutas de sesión: selector de usuarios de demo, inicio de sesión y perfil."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, HTTPException, Request, status

from backend.app.auth import (
    PerfilUsuario,
    Sesion,
    SolicitudLogin,
    UsuarioActual,
    UsuarioDemo,
    iniciar_sesion,
    perfil,
    usuarios_demo,
)
from backend.config import get_settings

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/usuarios-demo", response_model=list[UsuarioDemo])
async def listar_usuarios_demo(request: Request) -> list[UsuarioDemo]:
    """Usuarios para el selector de la demo (uno por rol)."""
    st = request.app.state
    return await anyio.to_thread.run_sync(usuarios_demo, st.conectar, st.politicas)


@router.post("/demo-login", response_model=Sesion)
async def demo_login(datos: SolicitudLogin, request: Request) -> Sesion:
    """Inicia sesión como uno de los usuarios de demo. Regresa un token Bearer."""
    st = request.app.state
    try:
        return await anyio.to_thread.run_sync(
            iniciar_sesion, st.conectar, st.politicas, datos.username, get_settings().sesion_ttl_s
        )
    except LookupError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario de demo no válido.") from e


@router.get("/yo", response_model=PerfilUsuario)
async def yo(usuario: UsuarioActual, request: Request) -> PerfilUsuario:
    """Perfil y accesos del usuario de la sesión."""
    return perfil(usuario, request.app.state.politicas)
