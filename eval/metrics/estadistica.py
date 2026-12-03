"""Estadística mínima para el reporte: media, desviación, percentiles y el alfa
de Krippendorff (acuerdo entre evaluadores humanos)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def media(xs: Iterable[float | None]) -> float | None:
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def desviacion(xs: Iterable[float | None]) -> float | None:
    """Desviación estándar muestral (n - 1)."""
    v = [x for x in xs if x is not None]
    if len(v) < 2:
        return None
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


def percentil(xs: Iterable[float], p: float) -> float | None:
    """Percentil con interpolación lineal (mismo criterio que numpy por omisión)."""
    v = sorted(xs)
    if not v:
        return None
    k = (len(v) - 1) * p / 100
    i = math.floor(k)
    j = min(i + 1, len(v) - 1)
    return v[i] + (v[j] - v[i]) * (k - i)


def tasa(xs: Iterable[bool | None]) -> float | None:
    v = [bool(x) for x in xs if x is not None]
    return sum(v) / len(v) if v else None


def alfa_krippendorff(calificaciones: Sequence[Sequence[float | None]]) -> float | None:
    """Alfa de Krippendorff con métrica de intervalo.

    `calificaciones[e][u]` es la calificación del evaluador `e` a la unidad `u`
    (None si no la calificó). Solo cuentan las unidades con 2 o más
    calificaciones. 1 = acuerdo perfecto, 0 = acuerdo de azar.
    """
    unidades = []
    for u in range(max((len(f) for f in calificaciones), default=0)):
        valores = [f[u] for f in calificaciones if u < len(f) and f[u] is not None]
        if len(valores) >= 2:
            unidades.append(valores)
    n = sum(len(v) for v in unidades)
    if n < 2:
        return None
    # Desacuerdo observado: pares dentro de cada unidad, ponderados por 1/(m_u - 1).
    d_o = sum(
        sum((a - b) ** 2 for a in v for b in v) / (len(v) - 1) for v in unidades
    ) / n  # fmt: skip
    todos = [x for v in unidades for x in v]
    # Desacuerdo esperado: todos los pares de valores, sin importar la unidad.
    d_e = sum((a - b) ** 2 for a in todos for b in todos) / (n * (n - 1))
    if d_e == 0:
        return 1.0 if d_o == 0 else None
    return 1 - d_o / d_e
