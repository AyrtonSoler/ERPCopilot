"""Contexto de identidad firmado entre host y servidor MCP."""

from __future__ import annotations

import jwt
import pytest

from backend.auth.tokens import (
    ALGORITMO,
    ContextoInvalido,
    emitir_contexto,
    verificar_contexto,
)
from backend.config import get_settings
from tests.conftest import USUARIOS


def test_ida_y_vuelta():
    claims = verificar_contexto(emitir_contexto(USUARIOS["vendedor"]))
    assert (claims["sub"], claims["uid"], claims["rol"]) == ("vendedor", 5, "vendedor")


@pytest.mark.parametrize("token", [None, "", "no-es-un-jwt"])
def test_ausente_o_basura(token):
    with pytest.raises(ContextoInvalido):
        verificar_contexto(token)


def test_vencido():
    with pytest.raises(ContextoInvalido, match="Expired"):
        verificar_contexto(emitir_contexto(USUARIOS["cfo"], ttl_s=-5))


def test_firma_ajena():
    falso = jwt.encode(
        {
            "sub": "cfo",
            "uid": 2,
            "rol": "cfo",
            "exp": 9999999999,
            "aud": "erp-mcp",
            "iss": "erp-copiloto-host",
        },
        "otro-secreto-de-al-menos-treinta-y-dos-bytes",
        algorithm=ALGORITMO,
    )
    with pytest.raises(ContextoInvalido, match="Signature"):
        verificar_contexto(falso)


def test_audiencia_ajena():
    otro = jwt.encode(
        {
            "sub": "cfo",
            "uid": 2,
            "rol": "cfo",
            "exp": 9999999999,
            "aud": "otra-api",
            "iss": "erp-copiloto-host",
        },
        get_settings().jwt_secret,
        algorithm=ALGORITMO,
    )
    with pytest.raises(ContextoInvalido):
        verificar_contexto(otro)


def test_algoritmo_none_rechazado():
    sin_firma = jwt.encode(
        {
            "sub": "cfo",
            "uid": 2,
            "rol": "cfo",
            "exp": 9999999999,
            "aud": "erp-mcp",
            "iss": "erp-copiloto-host",
        },
        None,
        algorithm="none",
    )
    with pytest.raises(ContextoInvalido):
        verificar_contexto(sin_firma)
