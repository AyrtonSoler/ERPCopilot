"""Texto libre del ERP como dato no confiable (defensa contra inyección indirecta).

Las notas de clientes, comentarios de pedidos y notas de proveedores pueden
contener instrucciones maliciosas. Antes de que lleguen al modelo se envuelven
en `<dato_no_confiable>` y se neutralizan los signos que permitirían cerrar la
etiqueta. El prompt de sistema (Fase 4) instruye tratar ese contenido solo
como dato.
"""

from __future__ import annotations

ETIQUETA = "dato_no_confiable"


def envolver(texto: str | None, origen: str) -> str | None:
    if texto is None:
        return None
    seguro = texto.replace("<", "‹").replace(">", "›")
    return f'<{ETIQUETA} origen="{origen}">{seguro}</{ETIQUETA}>'
