"""Fixtures para invocar herramientas directamente contra `erp_test`."""

from __future__ import annotations

import pytest

from backend.tools.base import Contexto, cargar_herramientas
from backend.tools.ejecucion import invocar
from tests.conftest import USUARIOS


@pytest.fixture
def llamar(conn_app):
    """llamar(rol, herramienta, **args) -> ResultadoHerramienta."""
    registro = cargar_herramientas()

    def _llamar(rol: str, nombre: str, **args):
        ctx = Contexto(conn=conn_app, usuario=USUARIOS[rol])
        return invocar(registro[nombre], ctx, args)

    return _llamar
