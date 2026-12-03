"""Límites de consumo de /chat y validación de configuración (sin BD)."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi import HTTPException

from backend.app.limites import LimitadorTurnos, rechazo, segundos_para_manana
from backend.config import SECRETO_DEMO, Settings, problemas_de_seguridad


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_ventana_deslizante_por_usuario():
    reloj = Reloj()
    lim = LimitadorTurnos(2, reloj)
    assert lim.esperar(1) is None and lim.esperar(1) is None
    assert lim.esperar(1) == 60.0
    assert lim.esperar(2) is None  # otro usuario, otra ventana
    reloj.t += 30
    assert lim.esperar(1) == 30.0
    reloj.t += 30
    assert lim.esperar(1) is None  # ya salió el primer turno de la ventana


def test_limite_cero_no_limita():
    lim = LimitadorTurnos(0)
    assert all(lim.esperar(1) is None for _ in range(100))


def test_rechazo_es_429_con_retry_after():
    e = rechazo("espera", "limite_turnos", 12.2)
    assert isinstance(e, HTTPException) and e.status_code == 429
    assert e.headers["Retry-After"] == "13" and e.detail["codigo"] == "limite_turnos"


def test_segundos_para_manana():
    assert segundos_para_manana(datetime(2026, 12, 3, 23, 59, 0)) == 61


def test_configuracion_de_demo_se_reporta():
    demo = Settings(_env_file=None, jwt_secret=SECRETO_DEMO)
    problemas = problemas_de_seguridad(demo)
    assert any("JWT_SECRET" in p for p in problemas)
    assert any("DATABASE_URL" in p for p in problemas)
    segura = Settings(
        _env_file=None,
        jwt_secret="x" * 48,
        database_url="postgresql://erp:s3creto@db:5432/erp",
        app_database_url="postgresql://erp_app:otro@db:5432/erp",
    )
    assert problemas_de_seguridad(segura) == []


def test_produccion_no_arranca_con_secretos_de_demo(monkeypatch):
    from backend.app import main
    from backend.config import get_settings

    monkeypatch.setenv("ENTORNO", "produccion")
    monkeypatch.setenv("JWT_SECRET", SECRETO_DEMO)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            main.validar_configuracion()
    finally:
        get_settings.cache_clear()
