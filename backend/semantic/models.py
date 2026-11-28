"""Modelos Pydantic de la capa semántica.

`ConsultaEstructurada` es lo **único** que el LLM produce para pedir datos
analíticos: nombres de métrica y dimensión del catálogo, filtros con valores
y un periodo. Nunca SQL. El compilador la valida contra el catálogo y el rol.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PeriodoRelativo = Literal[
    "este_mes",
    "mes_anterior",
    "mes_actual_y_anterior",
    "este_trimestre",
    "trimestre_anterior",
    "trimestre_actual_y_anterior",
    "este_anio",
    "anio_anterior",
    "anio_actual_y_anterior",
    "ultimos_30_dias",
    "ultimos_90_dias",
    "ultimos_12_meses",
    "todo",
]


class Periodo(BaseModel):
    """Periodo relativo a la fecha de corte, o un rango explícito de fechas."""

    model_config = ConfigDict(extra="forbid")

    relativo: PeriodoRelativo | None = Field(
        default=None, description="Periodo relativo a la fecha de corte del ERP."
    )
    desde: date | None = Field(default=None, description="Inicio del rango (inclusive).")
    hasta: date | None = Field(default=None, description="Fin del rango (inclusive).")

    @model_validator(mode="after")
    def _uno_u_otro(self) -> Periodo:
        if self.relativo is not None and (self.desde or self.hasta):
            raise ValueError("usa `relativo` o `desde`/`hasta`, no ambos")
        if self.relativo is None and not (self.desde and self.hasta):
            raise ValueError("un rango explícito necesita `desde` y `hasta`")
        if self.desde and self.hasta and self.desde > self.hasta:
            raise ValueError("`desde` no puede ser posterior a `hasta`")
        return self


class Filtro(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: str = Field(description="Nombre de una dimensión del catálogo.")
    operador: Literal["en", "no_en"] = Field(
        default="en", description="`en`: el valor está en la lista; `no_en`: lo excluye."
    )
    valores: list[str] = Field(
        min_length=1,
        max_length=50,
        description="Etiquetas o claves de la dimensión (p. ej. 'CEDIS Mérida' o 'MER').",
    )


class Orden(BaseModel):
    model_config = ConfigDict(extra="forbid")

    por: str = Field(description="Métrica o dimensión de la consulta.")
    descendente: bool = True


class ConsultaEstructurada(BaseModel):
    """Consulta analítica que el LLM propone y el compilador valida."""

    model_config = ConfigDict(extra="forbid")

    metricas: list[str] = Field(min_length=1, max_length=4)
    dimensiones: list[str] = Field(default_factory=list, max_length=3)
    filtros: list[Filtro] = Field(default_factory=list, max_length=8)
    periodo: Periodo | None = Field(
        default=None, description="Si se omite, se usa todo el historial disponible."
    )
    orden: Orden | None = None
    limite: int = Field(default=100, ge=1, le=500)


class ColumnaResultado(BaseModel):
    nombre: str
    etiqueta: str
    tipo: Literal["dimension", "metrica"]
    unidad: str | None = None


class PeriodoResuelto(BaseModel):
    descripcion: str
    desde: date | None = None
    hasta: date | None = None


class ResultadoConsulta(BaseModel):
    """Salida estructurada de `consultar_metrica`."""

    columnas: list[ColumnaResultado]
    filas: list[dict[str, Any]]
    periodo: PeriodoResuelto
    fecha_corte: date
    alcance_aplicado: str | None = None
    advertencias: list[str] = Field(default_factory=list)
    sql: str = Field(description="Consulta generada (para el botón 'ver consulta').")
    parametros: list[Any] = Field(default_factory=list)
    truncado: bool = False
