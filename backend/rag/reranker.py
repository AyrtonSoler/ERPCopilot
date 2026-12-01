"""Reordenamiento de candidatos con un cross-encoder multilingüe.

`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (~470 MB, corre en CPU) puntúa
cada par (consulta, fragmento) leyendo ambos a la vez, lo que distingue mejor
que la similitud de vectores qué fragmento *responde* la pregunta. Si el modelo
no está disponible, el recuperador conserva el orden de la fusión RRF.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Protocol

log = logging.getLogger(__name__)

MODELO_RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


class Reordenador(Protocol):
    nombre: str

    def puntuar(self, consulta: str, textos: list[str]) -> list[float]: ...


class ReordenadorMMarco:
    nombre = "mmarco-mMiniLMv2"

    def __init__(self, modelo: str = MODELO_RERANKER):
        from sentence_transformers import CrossEncoder  # carga diferida

        from backend.rag.embeddings import cargar_local_o_descargar

        self._m = cargar_local_o_descargar(CrossEncoder, modelo, max_length=512)

    def puntuar(self, consulta: str, textos: list[str]) -> list[float]:
        if not textos:
            return []
        pares = [(consulta, t) for t in textos]
        return [float(x) for x in self._m.predict(pares, show_progress_bar=False)]


@lru_cache
def obtener_reordenador(nombre: str) -> Reordenador | None:
    """None si está desactivado (`ninguno`) o si el modelo no se pudo cargar."""
    if nombre in ("", "ninguno", "none"):
        return None
    if nombre in ("mmarco", ReordenadorMMarco.nombre):
        try:
            return ReordenadorMMarco()
        except Exception:  # noqa: BLE001 - sin red o sin modelo: se sigue sin reranker
            log.exception("no se pudo cargar el reranker; se usa el orden RRF")
            return None
    raise ValueError(f"reranker desconocido: {nombre} (usa mmarco o ninguno)")
