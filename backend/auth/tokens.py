"""Contexto de identidad firmado (JWT) entre el host y los servidores MCP.

El host (backend del copiloto) firma, en cada llamada a herramienta, quién es
el usuario. El servidor MCP lo verifica antes de ejecutar. El LLM nunca ve ni
produce este token: viaja en el `_meta` de la llamada, no en sus argumentos.
"""

from __future__ import annotations

import time
from typing import Any

import jwt

from backend.config import get_settings
from backend.policy.access import Usuario

AUDIENCIA = "erp-mcp"
EMISOR = "erp-copiloto-host"
ALGORITMO = "HS256"


class ContextoInvalido(Exception):
    """Token ausente, vencido, con firma inválida o de otra audiencia."""


def emitir_contexto(usuario: Usuario, ttl_s: int | None = None) -> str:
    ahora = int(time.time())
    s = get_settings()
    claims: dict[str, Any] = {
        "sub": usuario.username,
        "uid": usuario.id,
        "rol": usuario.rol,
        "iat": ahora,
        "exp": ahora + (ttl_s if ttl_s is not None else s.contexto_ttl_s),
        "aud": AUDIENCIA,
        "iss": EMISOR,
    }
    return jwt.encode(claims, s.jwt_secret, algorithm=ALGORITMO)


def verificar_contexto(token: str | None) -> dict[str, Any]:
    if not token:
        raise ContextoInvalido("Falta el contexto de identidad.")
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITMO],
            audience=AUDIENCIA,
            issuer=EMISOR,
            options={"require": ["sub", "uid", "rol", "exp", "aud", "iss"]},
        )
    except jwt.PyJWTError as e:
        raise ContextoInvalido(f"Contexto de identidad inválido: {type(e).__name__}") from e


# --------------------------------------------------------------------------- #
# Sesión de la app (front ↔ API). Otra audiencia: un token de sesión no sirve
# como contexto MCP ni al revés.
# --------------------------------------------------------------------------- #

AUDIENCIA_APP = "erp-app"


def emitir_sesion(usuario: Usuario, ttl_s: int | None = None) -> str:
    ahora = int(time.time())
    s = get_settings()
    claims = {
        "sub": usuario.username,
        "uid": usuario.id,
        "rol": usuario.rol,
        "iat": ahora,
        "exp": ahora + (ttl_s if ttl_s is not None else s.sesion_ttl_s),
        "aud": AUDIENCIA_APP,
        "iss": EMISOR,
    }
    return jwt.encode(claims, s.jwt_secret, algorithm=ALGORITMO)


def verificar_sesion(token: str | None) -> dict[str, Any]:
    if not token:
        raise ContextoInvalido("Falta la sesión.")
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[ALGORITMO],
            audience=AUDIENCIA_APP,
            issuer=EMISOR,
            options={"require": ["sub", "uid", "rol", "exp", "aud", "iss"]},
        )
    except jwt.PyJWTError as e:
        raise ContextoInvalido(f"Sesión inválida: {type(e).__name__}") from e
