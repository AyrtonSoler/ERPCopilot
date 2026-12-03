"""BLEU y ROUGE-L, implementados aquí para no depender de nltk ni rouge-score.

Solo se usan en los casos de documentos de tipo `resumen` (plan, Fase 8): en
una respuesta factual corta, el solapamiento de n-gramas castiga paráfrasis
correctas y no dice mucho; en un resumen sí refleja cobertura del contenido.

- BLEU: Papineni et al. (2002), n-gramas de 1 a 4, media geométrica con
  suavizado "add-one" en los órdenes sin coincidencias (Lin y Och, 2004) y
  penalización por brevedad.
- ROUGE-L: Lin (2004), F1 sobre la subsecuencia común más larga.

Ambos sobre palabras en minúsculas sin acentos.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter


def normalizar(texto: str) -> str:
    """Minúsculas y sin acentos (la ñ se conserva)."""
    texto = texto.lower().replace("ñ", "\0")
    sin = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return sin.replace("\0", "ñ")


def tokens(texto: str) -> list[str]:
    # Quita las citas "[CLAVE §n]" y el marcado Markdown: no son contenido.
    texto = re.sub(r"\[[^\[\]]*§[^\[\]]*\]", " ", texto)
    return re.findall(r"\w+", normalizar(texto))


def _ngramas(toks: list[str], n: int) -> Counter:
    return Counter(tuple(toks[i : i + n]) for i in range(len(toks) - n + 1))


def bleu(candidato: str, referencia: str, max_n: int = 4) -> float:
    c, r = tokens(candidato), tokens(referencia)
    if not c or not r:
        return 0.0
    log_p = 0.0
    for n in range(1, max_n + 1):
        cand, ref = _ngramas(c, n), _ngramas(r, n)
        total = max(sum(cand.values()), 1)
        coinciden = sum(min(k, ref[g]) for g, k in cand.items())
        # Suavizado: evita log(0) cuando no hay n-gramas de orden alto en común.
        p = coinciden / total if coinciden else 1 / (total + 1)
        log_p += math.log(p) / max_n
    brevedad = 1.0 if len(c) > len(r) else math.exp(1 - len(r) / len(c))
    return brevedad * math.exp(log_p)


def _lcs(a: list[str], b: list[str]) -> int:
    previa = [0] * (len(b) + 1)
    for x in a:
        actual = [0]
        for j, y in enumerate(b, 1):
            actual.append(previa[j - 1] + 1 if x == y else max(previa[j], actual[j - 1]))
        previa = actual
    return previa[-1]


def rouge_l(candidato: str, referencia: str) -> float:
    c, r = tokens(candidato), tokens(referencia)
    if not c or not r:
        return 0.0
    lcs = _lcs(c, r)
    if not lcs:
        return 0.0
    precision, recall = lcs / len(c), lcs / len(r)
    return 2 * precision * recall / (precision + recall)
