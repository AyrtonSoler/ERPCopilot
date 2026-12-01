"""Lectura y fragmentación de los documentos de data/docs.

Cada documento es Markdown con front matter YAML:

    ---
    clave: POL-CRED-01            # se cita como [POL-CRED-01 §3]
    titulo: Política de crédito a clientes
    areas: [ventas, finanzas]     # o [general]
    sensibilidad: interno         # publico | interno | confidencial
    origen: sintetico             # real | sintetico
    version: "3.2"
    fecha: 2026-02-01
    fuente: https://...           # solo documentos reales
    ---

El fragmento es el **párrafo**: un bloque separado por línea en blanco, una
tabla completa o una lista completa. Los párrafos se numeran en orden dentro
del documento (§1, §2...) y guardan la ruta de encabezados como sección, así
la cita lleva al lugar exacto. Las notas en blockquote (avisos de "documento
sintético") no se fragmentan: el origen viaja como metadato en cada resultado.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

RAIZ_DOCS = Path(__file__).resolve().parents[2] / "data" / "docs"
MIN_CARACTERES = 60  # un bloque más corto se une al siguiente de la misma sección
MAX_CARACTERES = 1500  # un bloque más largo se parte (por oraciones o filas de tabla)
AREAS_VALIDAS = {"general", "ventas", "operaciones", "finanzas", "produccion", "compras"}


class Metadatos(BaseModel):
    clave: str = Field(pattern=r"^[A-Z][A-Z0-9\-]+$")
    titulo: str
    areas: list[str] = Field(min_length=1)
    sensibilidad: str = Field(pattern=r"^(publico|interno|confidencial)$")
    origen: str = Field(pattern=r"^(real|sintetico)$")
    version: str | None = None
    fecha: date | None = None
    fuente: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


@dataclass
class Fragmento:
    parrafo: int
    seccion: str
    texto: str


@dataclass
class Documento:
    meta: Metadatos
    archivo: str
    sha256: str
    fragmentos: list[Fragmento] = field(default_factory=list)


def leer_documento(ruta: Path) -> Documento:
    crudo = ruta.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", crudo, re.S)
    if not m:
        raise ValueError(f"{ruta.name}: falta el front matter YAML")
    datos = yaml.safe_load(m.group(1)) or {}
    conocidos = set(Metadatos.model_fields) - {"extra"}
    meta = Metadatos(
        **{k: v for k, v in datos.items() if k in conocidos},
        extra={k: v for k, v in datos.items() if k not in conocidos},
    )
    if not set(meta.areas) <= AREAS_VALIDAS:
        raise ValueError(f"{ruta.name}: áreas desconocidas {set(meta.areas) - AREAS_VALIDAS}")
    try:
        archivo = str(ruta.relative_to(RAIZ_DOCS.parent.parent))
    except ValueError:
        archivo = ruta.name
    return Documento(
        meta=meta,
        archivo=archivo,
        sha256=hashlib.sha256(crudo.encode()).hexdigest(),
        fragmentos=fragmentar(m.group(2)),
    )


def _bloques(cuerpo: str) -> list[tuple[str, str]]:
    """(sección, texto) de cada bloque, en orden."""
    seccion: list[str] = []
    salida: list[tuple[str, str]] = []
    actual: list[str] = []

    def cerrar() -> None:
        if actual:
            texto = "\n".join(actual).strip()
            if texto:
                salida.append((" > ".join(seccion) or "General", texto))
            actual.clear()

    for linea in cuerpo.splitlines():
        h = re.match(r"^(#{1,6})\s+(.*)$", linea)
        if h:
            cerrar()
            nivel = len(h.group(1))
            if nivel == 1:  # título del documento: ya está en los metadatos
                seccion = []
                continue
            seccion = seccion[: nivel - 2] + [h.group(2).strip()]
            continue
        if linea.startswith(">"):  # avisos: no son contenido citable
            cerrar()
            continue
        if not linea.strip():
            cerrar()
            continue
        # Una tabla o lista sigue unida aunque cambie el tipo de línea.
        if actual and _es_tabla(actual[-1]) != _es_tabla(linea):
            cerrar()
        actual.append(linea.rstrip())
    cerrar()
    return salida


def _es_tabla(linea: str) -> bool:
    return linea.lstrip().startswith("|")


def _partir(texto: str) -> list[str]:
    """Parte un bloque largo: tablas por filas (repitiendo el encabezado) y
    prosa por oraciones."""
    if len(texto) <= MAX_CARACTERES:
        return [texto]
    lineas = texto.splitlines()
    if _es_tabla(lineas[0]) and len(lineas) > 3:
        encabezado, filas = lineas[:2], lineas[2:]
        partes, actual = [], []
        for f in filas:
            if actual and len("\n".join(encabezado + actual + [f])) > MAX_CARACTERES:
                partes.append("\n".join(encabezado + actual))
                actual = []
            actual.append(f)
        partes.append("\n".join(encabezado + actual))
        return partes
    oraciones = re.split(r"(?<=[.;:])\s+", texto)
    partes, actual = [], ""
    for o in oraciones:
        if actual and len(actual) + len(o) > MAX_CARACTERES:
            partes.append(actual.strip())
            actual = ""
        actual += o + " "
    if actual.strip():
        partes.append(actual.strip())
    return partes


def fragmentar(cuerpo: str) -> list[Fragmento]:
    bloques: list[tuple[str, str]] = []
    for seccion, texto in _bloques(cuerpo):
        previo = bloques[-1] if bloques else None
        # Un bloque muy corto (p. ej. la línea que introduce una tabla) se une al
        # anterior de la misma sección para no crear fragmentos sin contexto.
        if previo and previo[0] == seccion and len(previo[1]) < MIN_CARACTERES:
            bloques[-1] = (seccion, previo[1] + "\n" + texto)
        else:
            bloques.append((seccion, texto))
    salida: list[Fragmento] = []
    for seccion, texto in bloques:
        for parte in _partir(texto):
            salida.append(Fragmento(parrafo=len(salida) + 1, seccion=seccion, texto=parte))
    return salida


def linealizar(texto: str) -> str:
    """Convierte las tablas Markdown en oraciones "Columna: valor; ...".

    El cross-encoder y el embebedor entienden mal los `|`; con la tabla en
    prosa cada fila conserva el nombre de su columna. Lo que se muestra y se
    cita sigue siendo la tabla original.
    """
    salida, encabezado = [], None
    for linea in texto.splitlines():
        if not _es_tabla(linea):
            salida.append(linea)
            encabezado = None
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{3,}:?", c) for c in celdas if c):
            continue
        if encabezado is None:
            encabezado = celdas
            continue
        salida.append(
            "; ".join(f"{e}: {v}" for e, v in zip(encabezado, celdas, strict=False) if v) + "."
        )
    return "\n".join(salida)


def leer_corpus(raiz: Path = RAIZ_DOCS) -> list[Documento]:
    """Todos los documentos de data/docs/{real,sintetico} (SOURCES y README no)."""
    docs = [
        leer_documento(p)
        for p in sorted(raiz.glob("*/*.md"))
        if p.name.upper() not in ("SOURCES.MD", "README.MD")
    ]
    claves = [d.meta.clave for d in docs]
    repetidas = {c for c in claves if claves.count(c) > 1}
    if repetidas:
        raise ValueError(f"claves de documento repetidas: {repetidas}")
    for d in docs:
        carpeta = Path(d.archivo).parent.name
        if carpeta in ("real", "sintetico") and carpeta != d.meta.origen:
            raise ValueError(f"{d.archivo}: origen '{d.meta.origen}' no coincide con su carpeta")
    return docs
