"""Filtro de alcance (nivel P) compartido por el compilador y las herramientas.

Dado qué columnas de una consulta identifican al vendedor, al CEDIS o a la
planta, devuelve la condición SQL parametrizada que limita las filas al
alcance del usuario. Si no hay forma de aplicarlo, rechaza (falla cerrada).
"""

from __future__ import annotations

from typing import Any

from backend.policy.access import CodigoRechazo, PermisoDenegado, Politicas, Usuario


def condicion_alcance(
    columnas: dict[str, str], usuario: Usuario, politicas: Politicas, contexto: str = ""
) -> tuple[str, list[Any], str]:
    """Regresa (condición SQL, parámetros, descripción legible).

    `columnas` mapea tipo de alcance -> expresión SQL con el id correspondiente:
    {"vendedor_id": "p.vendedor_id", "cedis": "p.cedis_id", "plantas": "op.planta_id"}.
    """
    a = usuario.alcance or {}
    if "vendedor_id" in a and "vendedor_id" in columnas:
        return f"{columnas['vendedor_id']} = %s", [int(a["vendedor_id"])], "tu cartera"
    if "cedis" in a and "cedis" in columnas:
        cedis = [str(c) for c in a["cedis"]]
        cond = f"{columnas['cedis']} IN (SELECT id FROM erp.cedis WHERE clave = ANY(%s))"
        return cond, [cedis], "CEDIS " + ", ".join(cedis)
    if "plantas" in a and "plantas" in columnas:
        plantas = [str(p) for p in a["plantas"]]
        cond = f"{columnas['plantas']} IN (SELECT id FROM erp.plantas WHERE clave = ANY(%s))"
        return cond, [plantas], "planta " + ", ".join(plantas)
    raise PermisoDenegado(
        CodigoRechazo.SIN_ALCANCE,
        f"No puedo limitar esta consulta a tu alcance ({politicas.rol(usuario).nombre}), "
        "así que no puedo responderla.",
        f"rol={usuario.rol} contexto={contexto} alcance={a}",
    )
