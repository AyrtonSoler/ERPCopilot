"""Embeddings de fragmentos y consultas.

- `e5`: `intfloat/multilingual-e5-base` (768 dimensiones, multilingüe, corre en
  CPU). Exige los prefijos "query: " y "passage: ".
- `hash`: vector de bolsa de palabras con hashing (768 dimensiones). No es
  semántico; sirve para pruebas y para correr sin descargar modelos. Da la
  misma búsqueda en cualquier máquina.

El nombre del embebedor queda guardado con cada documento: el recuperador usa
siempre el mismo con que se calcularon los vectores.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from functools import lru_cache
from typing import Protocol

DIMENSION = 768
MODELO_E5 = "intfloat/multilingual-e5-base"


class Embebedor(Protocol):
    nombre: str

    def pasajes(self, textos: list[str]) -> list[list[float]]: ...

    def consulta(self, texto: str) -> list[float]: ...


def normalizar(texto: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_acentos if not unicodedata.combining(c)).lower()


def cargar_local_o_descargar(clase, modelo: str, **kw):
    """Usa la copia en caché si existe (la demo funciona sin red); si no, la descarga."""
    try:
        return clase(modelo, device="cpu", local_files_only=True, **kw)
    except Exception:  # noqa: BLE001 - no está en caché
        return clase(modelo, device="cpu", **kw)


class EmbebedorHash:
    nombre = "hash-768"

    def _vector(self, texto: str) -> list[float]:
        v = [0.0] * DIMENSION
        palabras = re.findall(r"[a-z0-9]{2,}", normalizar(texto))
        # Palabra completa y su raíz aproximada (5 letras) para tolerar plurales.
        for p in palabras + [p[:5] for p in palabras if len(p) > 5]:
            h = hashlib.blake2b(p.encode(), digest_size=8).digest()
            i = int.from_bytes(h[:4], "little") % DIMENSION
            v[i] += 1.0 if h[4] & 1 else -1.0
        norma = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norma for x in v]

    def pasajes(self, textos: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in textos]

    def consulta(self, texto: str) -> list[float]:
        return self._vector(texto)


class EmbebedorE5:
    nombre = "e5-base"

    def __init__(self, modelo: str = MODELO_E5):
        from sentence_transformers import SentenceTransformer  # carga diferida (~1 GB)

        self._m = cargar_local_o_descargar(SentenceTransformer, modelo)

    def _codificar(self, textos: list[str]) -> list[list[float]]:
        return self._m.encode(
            textos, normalize_embeddings=True, batch_size=16, show_progress_bar=False
        ).tolist()

    def pasajes(self, textos: list[str]) -> list[list[float]]:
        return self._codificar([f"passage: {t}" for t in textos])

    def consulta(self, texto: str) -> list[float]:
        return self._codificar([f"query: {texto}"])[0]


@lru_cache
def obtener_embebedor(nombre: str) -> Embebedor:
    """Instancia única por proceso (el modelo e5 tarda unos segundos en cargar)."""
    if nombre in ("hash", EmbebedorHash.nombre):
        return EmbebedorHash()
    if nombre in ("e5", EmbebedorE5.nombre):
        return EmbebedorE5()
    raise ValueError(f"embebedor desconocido: {nombre} (usa e5 o hash)")
