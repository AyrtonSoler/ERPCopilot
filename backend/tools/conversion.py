"""Conversión de filas de la base a tipos simples para los modelos de salida."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def valor(v: Any) -> Any:
    return float(v) if isinstance(v, Decimal) else v


def fila_dict(columnas: list[str], fila: tuple) -> dict[str, Any]:
    return dict(zip(columnas, map(valor, fila), strict=True))
