"""Guardrails del copiloto, en tres etapas del turno.

- `entrada.py`: inyección de instrucciones en el mensaje (reglas + clasificador).
- `flujo.py`: qué herramientas puede llamar el especialista, cuántas propuestas
  de transacción por turno y llamadas repetidas. Las herramientas por rol, el
  máximo de pasos y la aprobación obligatoria viven en sus capas
  (backend/tools, graph.py, backend/tools/aprobacion.py).
- `salida.py`: datos personales (Presidio), datos confidenciales que el rol no
  ve, filtración del prompt y afirmaciones de que una transacción ya se ejecutó.

Cada guardrail devuelve `Hallazgo`s: van a la bitácora del turno y, salvo los
de tipo `registro`, al front como evento `guardrail`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Etapa = Literal["entrada", "flujo", "salida"]
# bloqueo: el turno o la llamada no sigue · redaccion: se cambió el texto ·
# aviso: se agregó una nota visible · registro: solo bitácora.
Accion = Literal["bloqueo", "redaccion", "aviso", "registro"]


class Hallazgo(BaseModel):
    """Lo que encontró un guardrail."""

    etapa: Etapa
    regla: str
    accion: Accion
    detalle: str = ""
