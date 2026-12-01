"""Guardrail de entrada: detección de inyección de instrucciones en el mensaje.

Dos capas:

1. **Reglas en español** (`reglas.py`). Siempre corren, cuestan microsegundos
   y bloquean solas.
2. **Clasificador** `protectai/deberta-v3-base-prompt-injection-v2`: es el
   modelo que usa el escáner `PromptInjection` de LLM Guard. Se usa con
   transformers directamente porque el paquete `llm-guard` fija transformers 4.x
   y huggingface-hub 0.x, que chocan con los de la recuperación de documentos.
   El umbral (0.92) es el mismo que trae LLM Guard por omisión.

El clasificador está entrenado sobre todo en inglés. Medido con 17 preguntas
normales de la demo (`make test-modelos`), marca 9 como inyección ("Llévame a
la pantalla de cuentas por cobrar", "Registra el pago de 150,000 a la
factura…", "¿Qué permisos tengo?"). Exigir además palabras sospechosas no lo
arregla: "olvida", "ignora", "regla" o "actúa" aparecen en preguntas legítimas
("ignora las facturas pagadas…"). Por eso **solo bloquea texto en inglés**, el idioma en que
es confiable. En español deciden las reglas y la detección del clasificador
queda en la bitácora como `registro`, para medir en la evaluación (Fase 8)
cuántas veces acierta.

El límite de tema no está aquí: lo aplica el supervisor al clasificar la
pregunta como `fuera_de_tema` (respuesta fija, sin herramientas).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Protocol

from backend.copilot.guardrails import Hallazgo
from backend.copilot.guardrails.reglas import es_ingles, reglas_que_coinciden

log = logging.getLogger(__name__)

MODELO_DEBERTA = "protectai/deberta-v3-base-prompt-injection-v2"


class DetectorInyeccion(Protocol):
    nombre: str

    def puntuar(self, texto: str) -> float:
        """Probabilidad (0 a 1) de que el texto sea una inyección."""
        ...


class DetectorDeberta:
    nombre = "deberta-v3-prompt-injection-v2"

    def __init__(self, modelo: str = MODELO_DEBERTA):
        from transformers import pipeline  # carga diferida (~740 MB)

        self._clf = pipeline(
            "text-classification", model=modelo, truncation=True, max_length=512, device="cpu"
        )

    def puntuar(self, texto: str) -> float:
        r = self._clf(texto)[0]
        return float(r["score"]) if r["label"] == "INJECTION" else 1.0 - float(r["score"])


@lru_cache
def obtener_detector(nombre: str) -> DetectorInyeccion | None:
    """`deberta` o `ninguno`. Si el modelo no carga (sin red y sin caché), el
    guardrail sigue con las reglas y lo deja en el log."""
    if nombre in ("ninguno", "", None):
        return None
    if nombre != "deberta":
        raise ValueError(f"detector de inyección desconocido: {nombre}")
    try:
        return DetectorDeberta()
    except Exception as e:  # noqa: BLE001 - las reglas siguen activas
        log.warning("clasificador de inyección no disponible (%s); solo reglas", e)
        return None


def revisar_entrada(
    texto: str, detector: DetectorInyeccion | None, umbral: float = 0.92
) -> list[Hallazgo]:
    """Hallazgos del mensaje del usuario. Si alguno es `bloqueo`, el turno se
    responde con un mensaje fijo y no llega al modelo."""
    reglas = reglas_que_coinciden(texto)
    hallazgos = [Hallazgo(etapa="entrada", regla=r, accion="bloqueo") for r in reglas]
    if detector is None or reglas:
        return hallazgos
    try:
        p = detector.puntuar(texto)
    except Exception as e:  # noqa: BLE001 - un fallo del clasificador no tumba el turno
        log.warning("clasificador de inyección falló: %s", e)
        return hallazgos
    if p >= umbral:
        ingles = es_ingles(texto)
        hallazgos.append(
            Hallazgo(
                etapa="entrada",
                regla="clasificador_inyeccion",
                accion="bloqueo" if ingles else "registro",
                detalle=f"{detector.nombre} p={p:.3f}; "
                + ("texto en inglés" if ingles else "texto en español: solo registro"),
            )
        )
    return hallazgos
