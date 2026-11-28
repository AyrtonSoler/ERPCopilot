"""Configuración central leída de variables de entorno o del archivo .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Conexión de administración (crea el esquema y carga datos).
    database_url: str = "postgresql://erp:erp@localhost:5432/erp"
    # Conexión de la aplicación: rol sin privilegios, sujeto a RLS.
    app_database_url: str = "postgresql://erp_app:erp_app@localhost:5432/erp"
    seed: int = 42
    # Secreto para firmar el contexto de identidad que el host envía al servidor MCP.
    jwt_secret: str = "dev-inseguro-cambia-esto-en-produccion-32b"
    # Vigencia del contexto firmado de cada llamada a herramienta (segundos).
    contexto_ttl_s: int = 120


@lru_cache
def get_settings() -> Settings:
    return Settings()
