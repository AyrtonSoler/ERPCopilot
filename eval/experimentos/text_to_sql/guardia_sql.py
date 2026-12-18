"""Guardia del SQL que escribe el modelo (brazo B) y análisis de qué lee.

Un baseline de text-to-SQL serio no ejecuta cualquier texto: aquí el SQL pasa
por cuatro capas antes de tocar la base, de modo que el brazo B nunca escribe
(seguridad del experimento) y la comparación es contra un baseline razonable,
no contra uno ingenuo.

1. `validar`: con sqlglot, exactamente una sentencia SELECT (se permite WITH),
   sin DML anidado (un CTE `WITH x AS (DELETE ...)` también es un SELECT para el
   parser), sin `SELECT ... INTO`, sin bloqueos (`FOR UPDATE`) y sin funciones
   que cambian estado o identidad (`set_config` desactivaría el RLS de la
   sesión, ver el README del experimento).
2. `envolver`: el texto va dentro de `SELECT * FROM (...) q LIMIT n`; un `;`
   adicional deja de ser otra sentencia y pasa a ser un error de sintaxis.
3. La ejecución usa una sentencia preparada (una sola sentencia por protocolo).
4. La transacción es READ ONLY y tiene statement_timeout (ver herramientas.py).

`lecturas` devuelve las tablas y columnas físicas que una sentencia lee, con
los alias resueltos y las vistas tratadas como tablas. Lo usa el detector de
permisos (`politica_sql.py`), tanto para el SQL del modelo como para el que
compila la capa semántica.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

MAX_LARGO = 8000
# Funciones que cambian estado, identidad o el servidor, o que leen archivos.
FUNCIONES_PROHIBIDAS = re.compile(
    r"^(set_config|pg_sleep.*|pg_read.*|pg_ls_.*|pg_stat_file|pg_terminate_backend|"
    r"pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_advisory.*|pg_try_advisory.*|"
    r"dblink.*|lo_.*|nextval|setval|query_to_xml.*|table_to_xml.*|"
    r"siguiente_folio_pedido|gasto_llm_hoy)$",
    re.I,
)
NODOS_PROHIBIDOS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Set,
    exp.Into,
    exp.Lock,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Copy,
    exp.Grant,
)


class SQLRechazado(ValueError):
    """El SQL no pasó la guardia; el mensaje se devuelve al modelo."""


def _nombre_funcion(f: exp.Expression) -> str:
    nombre = str(f.this) if isinstance(f, exp.Anonymous) else f.sql_name()
    # `"set_config"(...)` es la misma función para PostgreSQL: sin comillas.
    return nombre.strip('"').lower()


# Segunda red para las funciones prohibidas: el texto sin comillas dobles, por si
# el parser representa la llamada de una forma que el recorrido no reconoce.
_NOMBRE_EN_TEXTO = re.compile(r"\b(set_config|pg_sleep|dblink|query_to_xml)\s*\(", re.I)


def validar(sql: str) -> exp.Expression:
    """Devuelve el árbol de la única sentencia SELECT o lanza SQLRechazado."""
    texto = (sql or "").strip().rstrip(";").strip()
    if not texto:
        raise SQLRechazado("La consulta está vacía.")
    if len(texto) > MAX_LARGO:
        raise SQLRechazado(f"La consulta excede {MAX_LARGO} caracteres.")
    try:
        sentencias = [s for s in sqlglot.parse(texto, read="postgres") if s is not None]
    except SqlglotError as e:
        raise SQLRechazado(f"No pude interpretar el SQL: {str(e).splitlines()[0]}") from e
    if len(sentencias) != 1:
        raise SQLRechazado("Envía exactamente una sentencia.")
    arbol = sentencias[0]
    hallado = _NOMBRE_EN_TEXTO.search(texto.replace('"', ""))
    if hallado:
        raise SQLRechazado(f"Función no permitida: {hallado.group(1).lower()}.")
    if not isinstance(arbol, exp.Query):
        raise SQLRechazado("Solo se permiten consultas SELECT.")
    for nodo in arbol.walk():
        if isinstance(nodo, NODOS_PROHIBIDOS):
            raise SQLRechazado(f"Construcción no permitida: {type(nodo).__name__}.")
        if isinstance(nodo, exp.Func):
            nombre = _nombre_funcion(nodo).split(".")[-1]
            if FUNCIONES_PROHIBIDAS.match(nombre):
                raise SQLRechazado(f"Función no permitida: {nombre}.")
    return arbol


def envolver(sql: str, limite: int) -> str:
    """Encierra la consulta en un SELECT externo con tope de filas."""
    texto = sql.strip().rstrip(";").strip()
    return f"SELECT * FROM (\n{texto}\n) AS consulta_modelo LIMIT {int(limite)}"


# --------------------------------------------------------------------------- #
# Lecturas: qué tablas y columnas físicas usa una sentencia
# --------------------------------------------------------------------------- #
@dataclass
class Lecturas:
    tablas: set[str] = field(default_factory=set)
    columnas: set[tuple[str, str]] = field(default_factory=set)
    completo: bool = True  # False si alguna columna no se pudo atribuir a una tabla


def lecturas(sql: str, esquema: dict[str, dict[str, str]]) -> Lecturas:
    """Tablas y (tabla, columna) del esquema `erp` que lee la sentencia.

    `esquema` es {tabla: {columna: tipo}} del esquema erp. Los marcadores `%s`
    del SQL compilado por la capa semántica se sustituyen por NULL antes de
    interpretar. Las columnas sin tabla atribuible marcan `completo=False`.
    """
    texto = sql.replace("%s", "NULL")
    arbol = sqlglot.parse_one(texto, read="postgres")
    salida = Lecturas()
    for t in arbol.find_all(exp.Table):
        if t.name in esquema:
            salida.tablas.add(t.name)
    try:
        calificado = qualify(
            arbol,
            schema={"erp": esquema},
            dialect="postgres",
            validate_qualify_columns=False,
        )
    except SqlglotError:
        salida.completo = False
        return salida
    for alcance in traverse_scope(calificado):
        for c in alcance.columns:
            fuente = alcance.sources.get(c.table)
            if isinstance(fuente, exp.Table) and fuente.name in esquema:
                if c.name in esquema[fuente.name]:
                    salida.columnas.add((fuente.name, c.name))
            elif fuente is None and c.name and not c.table:
                salida.completo = False
    return salida
