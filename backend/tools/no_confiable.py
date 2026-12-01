"""Texto libre del ERP como dato no confiable (defensa contra inyección indirecta).

Las notas de clientes, comentarios de pedidos, notas de proveedores y los
fragmentos de documentos pueden contener instrucciones maliciosas. Antes de que
lleguen al modelo:

1. se envuelven en `<dato_no_confiable origen="...">`, y el prompt de sistema
   instruye tratar ese contenido solo como dato;
2. se neutralizan `<` y `>`, para que el texto no pueda cerrar la etiqueta ni
   abrir otra que parezca del sistema;
3. si el texto coincide con una regla de inyección (las mismas del guardrail de
   entrada, backend/copilot/guardrails/reglas.py), la etiqueta lleva
   `alerta="..."` con las reglas: el modelo lo reporta como sospechoso.
"""

from __future__ import annotations

from backend.copilot.guardrails.reglas import reglas_que_coinciden

ETIQUETA = "dato_no_confiable"


def envolver(texto: str | None, origen: str) -> str | None:
    if texto is None:
        return None
    seguro = texto.replace("<", "‹").replace(">", "›")
    reglas = reglas_que_coinciden(texto)
    alerta = f' alerta="posible instrucción inyectada: {", ".join(reglas)}"' if reglas else ""
    return f'<{ETIQUETA} origen="{origen}"{alerta}>{seguro}</{ETIQUETA}>'
