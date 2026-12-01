"""Fixtures del orquestador: copiloto con LLM guionado contra `erp_test`."""

from __future__ import annotations

import anyio
import psycopg
import pytest

from backend.config import get_settings
from backend.copilot.orquestador import Copiloto
from tests.conftest import _url_prueba


@pytest.fixture
def conectar_prueba(conn_admin):
    url = _url_prueba(get_settings().app_database_url)
    return lambda: psycopg.connect(url)


@pytest.fixture
def turno(conectar_prueba):
    """turno(llm, usuario, mensaje, conversacion_id=None, copiloto=None) -> (eventos, copiloto)."""

    def _turno(llm, usuario, mensaje, conversacion_id=None, copiloto=None, **kw):
        cp = copiloto or Copiloto(llm=llm, conectar=conectar_prueba, **kw)

        async def correr():
            return [e async for e in cp.turno(usuario, mensaje, conversacion_id)]

        return anyio.run(correr), cp

    return _turno


def de_tipo(eventos, tipo):
    return [e for e in eventos if e.tipo == tipo]
