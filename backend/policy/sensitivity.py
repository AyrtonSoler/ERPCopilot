"""Sensibilidad de los campos del ERP (interno, confidencial, restringido).

La fuente es la tabla `erp.catalogo_campos` (backend/db/schema.sql). Las
herramientas de búsqueda de entidades usan `columnas_visibles` para decidir qué
columnas devolver; lo no permitido se omite antes de que el dato llegue al LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from backend.policy.access import AccesoArea


class Sensibilidad(StrEnum):
    INTERNO = "interno"
    CONFIDENCIAL = "confidencial"
    RESTRINGIDO = "restringido"


@dataclass(frozen=True)
class CatalogoCampos:
    """Sensibilidad y marca de texto libre por (tabla, columna)."""

    sensibilidad: dict[tuple[str, str], Sensibilidad]
    texto_libre: frozenset[tuple[str, str]]

    def de(self, tabla: str, columna: str) -> Sensibilidad:
        return self.sensibilidad.get((tabla, columna), Sensibilidad.INTERNO)

    def es_texto_libre(self, tabla: str, columna: str) -> bool:
        return (tabla, columna) in self.texto_libre

    def columnas_visibles(
        self, acceso: AccesoArea | None, tabla: str, columnas: list[str]
    ) -> list[str]:
        """Filtra las columnas que el acceso permite ver.

        - Sin acceso al área: ninguna.
        - Confidencial: solo con nivel T o A.
        - Restringido (datos personales): solo con `datos_personales` en el rol.
        """
        if acceso is None:
            return []
        visibles = []
        for c in columnas:
            s = self.de(tabla, c)
            if s is Sensibilidad.CONFIDENCIAL and not acceso.nivel.ve_confidencial:
                continue
            if s is Sensibilidad.RESTRINGIDO and not acceso.datos_personales:
                continue
            visibles.append(c)
        return visibles


def cargar_catalogo_campos(conn) -> CatalogoCampos:
    filas = conn.execute(
        "SELECT tabla, columna, sensibilidad, texto_libre FROM erp.catalogo_campos"
    ).fetchall()
    return CatalogoCampos(
        sensibilidad={(t, c): Sensibilidad(s) for t, c, s, _ in filas},
        texto_libre=frozenset((t, c) for t, c, _, libre in filas if libre),
    )
