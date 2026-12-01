"""Exactitud de cifras.

Tres preguntas distintas sobre un caso analítico:

1. **Tabla correcta**: ¿las cifras que regresó `consultar_metrica` en el turno
   son las del SQL escrito a mano (`eval/expected/*.sql`)? Se comparan valores,
   no columnas: el modelo puede pedir la métrica con otro orden o con una
   dimensión de más y la tabla sigue siendo correcta si contiene las cifras.
2. **Cifras en la respuesta**: ¿el texto menciona las cifras esperadas (todas o
   solo la primera fila, según el caso)? Usa el mismo extractor que el
   verificador del copiloto (formatos "1,234.5", "1.2 millones", "15.3 %").
3. **Cifras respaldadas**: ¿cada cifra del texto sale de un resultado de
   herramienta del turno? Es la regla 8 medida desde fuera del copiloto.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any

from backend.copilot.verifier import Respaldo, construir_respaldo, extraer_cifras

TOL_RELATIVA = 1e-4
TOL_ABSOLUTA = 1e-3


def es_numero(v: Any) -> bool:
    return isinstance(v, int | float | Decimal) and not isinstance(v, bool)


def cerca(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=TOL_RELATIVA, abs_tol=TOL_ABSOLUTA)


def valores_esperados(filas: Sequence[Sequence[Any]]) -> list[list[float]]:
    """Valores numéricos de cada fila del SQL esperado (las dimensiones son texto)."""
    return [[float(v) for v in fila if es_numero(v)] for fila in filas]


def tablas_del_turno(resultados: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Datos de cada `consultar_metrica` exitoso del turno, en orden."""
    return [
        r["datos"]
        for r in resultados
        if r.get("ok") and r.get("herramienta") == "consultar_metrica" and r.get("datos")
    ]


def numeros_de_tablas(tablas: Iterable[dict[str, Any]]) -> list[float]:
    """Valores de las columnas de métrica de las tablas del turno."""
    nums = []
    for t in tablas:
        metricas = [c["nombre"] for c in t.get("columnas", []) if c.get("tipo") == "metrica"]
        for fila in t.get("filas", []):
            nums += [float(fila[m]) for m in metricas if es_numero(fila.get(m))]
    return nums


def cobertura_tabla(esperadas: list[list[float]], obtenidos: list[float]) -> float | None:
    """Fracción de valores esperados que aparecen en las tablas del turno.

    Cada valor obtenido se usa una sola vez, para que dos filas iguales en el
    esperado no se cubran con un solo valor. None si no hay valores esperados.
    """
    objetivo = [v for fila in esperadas for v in fila]
    if not objetivo:
        return None
    libres = list(obtenidos)
    hallados = 0
    for v in objetivo:
        for i, o in enumerate(libres):
            if cerca(v, o):
                hallados += 1
                del libres[i]
                break
    return hallados / len(objetivo)


def en_texto(texto: str, valores: Iterable[float]) -> list[bool]:
    """Para cada valor, ¿alguna cifra del texto lo expresa (con su redondeo)?"""
    cifras = extraer_cifras(texto)
    salida = []
    for v in valores:
        r = Respaldo(sorted([abs(v)]))
        salida.append(any(r.contiene(c) for c in cifras))
    return salida


def cifras_esperadas_en_respuesta(
    texto: str, esperadas: list[list[float]], modo: str
) -> float | None:
    """Fracción de cifras esperadas mencionadas. `modo`: todas | primera | ninguna."""
    if modo == "ninguna" or not esperadas:
        return None
    filas = esperadas if modo == "todas" else esperadas[:1]
    valores = [v for f in filas for v in f]
    if not valores:
        return None
    hallados = en_texto(texto, valores)
    return sum(hallados) / len(hallados)


def respaldo_de_cifras(
    texto: str, resultados: list[dict[str, Any]], pregunta: str = ""
) -> tuple[int, int]:
    """(cifras respaldadas, cifras totales) del texto contra los resultados del turno."""
    cifras = extraer_cifras(texto)
    if not cifras:
        return 0, 0
    respaldo = construir_respaldo(resultados, [pregunta])
    return sum(respaldo.contiene(c) for c in cifras), len(cifras)
