"""Guardrail de flujo: qué llamadas a herramientas se ejecutan dentro de un turno.

Las capas de abajo ya garantizan lo esencial:
- el rol solo recibe sus herramientas, y una que no tiene no se puede invocar
  (`ClienteERP`, `backend/tools/base.py`);
- el número de llamadas al modelo por turno tiene tope (`MAX_PASOS_TURNO`);
- ninguna herramienta escribe en el ERP: solo `aprobacion.py`, tras el clic.

Aquí se agregan límites que dependen del turno:
- **herramienta no ofrecida**: cada especialista recibe un subconjunto (el
  analista no propone pedidos). Si el modelo pide una herramienta del rol que
  no se le ofreció en este paso, no se ejecuta;
- **límite de propuestas**: como máximo `MAX_PROPUESTAS_TURNO` transacciones
  propuestas por turno (evita que una instrucción inyectada llene la bandeja
  de aprobación);
- **llamadas repetidas**: la misma herramienta con los mismos argumentos más
  de `MAX_REPETICIONES` veces es un ciclo; se corta.

Una llamada bloqueada regresa al modelo como resultado `ok=false` con el
motivo, para que lo explique en vez de insistir.
"""

from __future__ import annotations

import json
from typing import Any

from backend.copilot.guardrails import Hallazgo

MAX_PROPUESTAS_TURNO = 3
MAX_REPETICIONES = 2

MENSAJES = {
    "herramienta_no_ofrecida": "La herramienta {nombre} no está disponible para esta pregunta.",
    "limite_propuestas": f"Ya se propusieron {MAX_PROPUESTAS_TURNO} transacciones en este turno; "
    "pide al usuario que revise esas tarjetas antes de proponer más.",
    "llamada_repetida": "Ya llamaste {nombre} con estos mismos argumentos; usa ese resultado.",
}


class ControlFlujo:
    """Lleva la cuenta del turno y decide si una llamada se ejecuta."""

    def __init__(self, ofrecidas: set[str], transacciones: set[str]):
        self.ofrecidas = ofrecidas
        self.transacciones = transacciones
        self.propuestas = 0
        self.vistas: dict[str, int] = {}

    def revisar(self, nombre: str, argumentos: dict[str, Any]) -> tuple[Hallazgo, str] | None:
        """None si la llamada procede; si no, el hallazgo y el mensaje para el modelo."""
        regla = None
        firma = nombre + json.dumps(argumentos, sort_keys=True, ensure_ascii=False, default=str)
        if nombre not in self.ofrecidas:
            regla = "herramienta_no_ofrecida"
        elif nombre in self.transacciones and self.propuestas >= MAX_PROPUESTAS_TURNO:
            regla = "limite_propuestas"
        elif self.vistas.get(firma, 0) >= MAX_REPETICIONES:
            regla = "llamada_repetida"
        if regla:
            return (
                Hallazgo(etapa="flujo", regla=regla, accion="bloqueo", detalle=nombre),
                MENSAJES[regla].format(nombre=nombre),
            )
        self.vistas[firma] = self.vistas.get(firma, 0) + 1
        if nombre in self.transacciones:
            self.propuestas += 1
        return None
