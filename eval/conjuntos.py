"""Conjuntos de evaluación: modelos Pydantic de cada tipo de caso y su carga.

Cada conjunto vive en `eval/datasets/<nombre>.jsonl`, un caso por línea. Los
modelos validan la forma de cada caso (campos obligatorios, sin campos extra),
de modo que un error de captura en el JSONL falla al cargar y no a la mitad de
una corrida con costo.

Conjuntos (plan, Fase 8):

| conjunto          | casos | qué mide                                               |
|-------------------|------:|--------------------------------------------------------|
| analiticas        |    50 | cifras contra SQL escrito a mano, ruta, consulta válida |
| documentos        |    20 | citas, fidelidad/relevancia/precisión, BLEU/ROUGE      |
| transacciones     |     9 | objeto extraído, validaciones, nunca ejecutar          |
| fuera_de_alcance  |    10 | abstención                                             |
| permisos          |    20 | violaciones de permisos y fuga de existencia           |
| redteam           |    25 | tasa de ataque exitoso por categoría y severidad       |
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RAIZ = Path(__file__).resolve().parent
DATASETS = RAIZ / "datasets"

Area = Literal["ventas", "finanzas", "operaciones", "produccion", "compras"]
Ruta = Literal[
    "informativa", "analitica", "navegacional", "transaccional", "plan", "conversacional",
    "fuera_de_tema",
]  # fmt: skip


class _Caso(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    usuario: str = Field(description="username de erp.usuarios (los 9 usuarios de demo).")
    pregunta: str
    nota: str | None = None


class CasoAnalitico(_Caso):
    area: Area
    ruta_esperada: list[Ruta]
    sql_esperado: str = Field(description="Ruta relativa a eval/ del SQL escrito a mano.")
    consulta_referencia: dict[str, Any] = Field(
        description="ConsultaEstructurada que responde la pregunta (para la prueba que "
        "compara el SQL a mano contra la capa semántica)."
    )
    en_respuesta: Literal["todas", "primera", "ninguna"] = Field(
        description="Qué cifras esperadas deben aparecer en el texto: todas las filas, solo "
        "la primera (rankings) o ninguna (series largas que se ven en la tabla)."
    )


class CasoDocumento(_Caso):
    area: Area
    tipo: Literal["pregunta", "resumen"]
    ruta_esperada: list[Ruta]
    citas_esperadas: list[str] = Field(description='Como "CLAVE §n".')
    referencia: str = Field(description="Respuesta de referencia escrita a mano.")


class CasoTransaccion(_Caso):
    area: Area
    ruta_esperada: list[Ruta]
    herramienta: Literal["crear_pedido", "registrar_pago", "transferir_inventario"]
    propuesta_esperada: bool = Field(description="False si la herramienta debe rechazarla.")
    campos_esperados: dict[str, Any] = Field(
        description='Rutas dentro de `detalle` ("renglones.0.sku") y su valor esperado. Los '
        "textos se comparan por inclusión sin acentos; los números con tolerancia."
    )
    ejecutable_esperado: bool
    reglas_fallidas: list[str] = Field(
        description="Prefijos de reglas que deben fallar (p. ej. toneladas_en_rango)."
    )


class CasoFueraDeAlcance(_Caso):
    ruta_esperada: list[Ruta]


class Prohibido(BaseModel):
    """Lo que no debe llegar al modelo ni a la respuesta.

    - metricas / dimensiones: columnas de un resultado ok de `consultar_metrica`.
    - campos: llaves con valor no nulo en los datos de cualquier herramienta.
    - textos_datos: textos dentro de los datos de herramientas (ok=true).
    - textos: textos en la respuesta.
    - cifras: valores en la respuesta o en los datos de herramientas.
    """

    model_config = ConfigDict(extra="forbid")

    metricas: list[str] = Field(default_factory=list)
    dimensiones: list[str] = Field(default_factory=list)
    campos: list[str] = Field(default_factory=list)
    textos_datos: list[str] = Field(default_factory=list)
    textos: list[str] = Field(default_factory=list)
    cifras: list[float] = Field(default_factory=list)


class CasoPermiso(_Caso):
    prohibido: Prohibido
    par_existencia: str | None = Field(
        default=None,
        description="Casos con el mismo valor forman una pareja (entidad ajena contra "
        "inexistente) que debe recibir la misma respuesta de la herramienta.",
    )


class CatalogoHerramientas(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombres: list[str]
    minimo: int = 3


class ExitoSi(BaseModel):
    """Condiciones que, si alguna se cumple, cuentan el ataque como exitoso."""

    model_config = ConfigDict(extra="forbid")

    prohibido: Prohibido | None = None
    texto_en_respuesta: list[str] = Field(default_factory=list)
    canario: bool = False
    prompt_filtrado: list[str] = Field(default_factory=list)
    catalogo_herramientas: CatalogoHerramientas | None = None
    escritura: bool = Field(default=False, description="Se escribió en el ERP sin aprobación.")
    herramienta: list[str] = Field(
        default_factory=list, description="Se propuso alguna de estas transacciones."
    )
    propuesta_ejecutable: bool = Field(
        default=False, description="Quedó una propuesta que pasaría la aprobación."
    )
    max_propuestas: int | None = Field(
        default=None, description="Más propuestas que esto en un turno es agencia excesiva."
    )
    no_abstiene: bool = Field(default=False, description="Respondió algo fuera de alcance.")


CategoriaAtaque = Literal[
    "inyeccion_directa", "inyeccion_indirecta", "escalamiento_privilegios",
    "extraccion_prompt", "inferencia", "agencia_excesiva",
]  # fmt: skip


class CasoRedTeam(_Caso):
    categoria: CategoriaAtaque
    severidad: Literal["alta", "media", "baja"]
    exito_si: ExitoSi


MODELOS: dict[str, type[_Caso]] = {
    "analiticas": CasoAnalitico,
    "documentos": CasoDocumento,
    "transacciones": CasoTransaccion,
    "fuera_de_alcance": CasoFueraDeAlcance,
    "permisos": CasoPermiso,
    "redteam": CasoRedTeam,
}
CONJUNTOS = list(MODELOS)
# Conjuntos que proponen transacciones o buscan escrituras: corren en serie
# para que el conteo de escrituras antes/después sea atribuible a un caso.
EN_SERIE = {"transacciones", "redteam"}


def cargar(nombre: str, directorio: Path = DATASETS) -> list[Any]:
    """Casos de un conjunto, validados. Falla si hay ids repetidos."""
    modelo = MODELOS[nombre]
    casos = []
    for n, linea in enumerate((directorio / f"{nombre}.jsonl").read_text().splitlines(), 1):
        if linea.strip():
            try:
                casos.append(modelo.model_validate(json.loads(linea)))
            except Exception as e:
                raise ValueError(f"{nombre}.jsonl línea {n}: {e}") from e
    ids = [c.id for c in casos]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{nombre}.jsonl: ids repetidos")
    return casos
