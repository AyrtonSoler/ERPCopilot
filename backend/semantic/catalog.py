"""Carga y valida el catálogo semántico.

Fuentes (todas YAML, versionadas en el repo y nunca escritas por el LLM):
- backend/semantic/hechos.yaml        modelo canónico (mapeo de tablas físicas)
- backend/semantic/dimensiones.yaml   dimensiones canónicas
- backend/packs/<area>/metrics.yaml   métricas de cada paquete de dominio

Todo identificador del catálogo se valida contra `IDENT` al cargar: el
compilador solo concatena texto que viene de aquí, nunca del LLM.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from backend.policy.sensitivity import Sensibilidad

RAIZ = Path(__file__).resolve().parents[1]
HECHOS_YAML = RAIZ / "semantic" / "hechos.yaml"
DIMENSIONES_YAML = RAIZ / "semantic" / "dimensiones.yaml"
PACKS = RAIZ / "packs"
AREAS = ("ventas", "operaciones", "finanzas", "produccion", "compras")

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")
REF = re.compile(r"\{([a-z][a-z0-9_]*)\}")

# Dimensiones de tiempo, de la más fina a la más gruesa, con su formato.
TIEMPOS = ("dia", "semana", "mes", "trimestre", "anio")
FORMATO_TIEMPO = {
    "dia": "to_char({f}, 'YYYY-MM-DD')",
    "semana": "to_char(date_trunc('week', {f}), 'IYYY-\"S\"IW')",
    "mes": "to_char(date_trunc('month', {f}), 'YYYY-MM')",
    "trimestre": "to_char(date_trunc('quarter', {f}), 'YYYY-\"T\"Q')",
    "anio": "to_char(date_trunc('year', {f}), 'YYYY')",
}
ALCANCES = ("vendedor_id", "cedis", "plantas")


class CatalogoInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Hecho:
    nombre: str
    descripcion: str
    desde: str
    joins: tuple[str, ...]
    filtro: str | None
    fecha: str | None
    granularidad_minima: str
    llaves: dict[str, str]
    alcance: dict[str, str]

    @property
    def es_foto(self) -> bool:
        """Sin fecha: es una foto a la fecha de corte y el periodo no aplica."""
        return self.fecha is None


@dataclass(frozen=True)
class Dimension:
    nombre: str
    etiqueta_ui: str
    nivel: str  # 'agregado' | 'entidad'
    tiempo: str | None
    requiere: str | None
    join: str | None
    etiqueta: str | None
    clave: str | None

    @property
    def es_entidad(self) -> bool:
        return self.nivel == "entidad"

    def aplica_a(self, hecho: Hecho) -> bool:
        if self.tiempo:
            return not hecho.es_foto and TIEMPOS.index(self.tiempo) >= TIEMPOS.index(
                hecho.granularidad_minima
            )
        return self.requiere in hecho.llaves


@dataclass(frozen=True)
class Metrica:
    nombre: str
    etiqueta_ui: str
    descripcion: str
    area: str
    unidad: str
    sensibilidad: Sensibilidad
    hecho: str | None = None
    expr: str | None = None
    formula: str | None = None

    @property
    def es_derivada(self) -> bool:
        return self.formula is not None

    @property
    def componentes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(REF.findall(self.formula or "")))


@dataclass(frozen=True)
class Catalogo:
    hechos: dict[str, Hecho]
    dimensiones: dict[str, Dimension]
    metricas: dict[str, Metrica]

    def cerradura(self, nombre: str) -> list[Metrica]:
        """La métrica y todas sus componentes (recursivo), sin repetir."""
        vistos: dict[str, Metrica] = {}

        def visitar(n: str) -> None:
            if n in vistos:
                return
            m = self.metricas[n]
            vistos[n] = m
            for c in m.componentes:
                visitar(c)

        visitar(nombre)
        return list(vistos.values())

    def bases(self, nombre: str) -> list[Metrica]:
        """Métricas simples (con hecho) de las que depende una métrica."""
        return [m for m in self.cerradura(nombre) if not m.es_derivada]


def _leer(ruta: Path) -> dict:
    return yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}


def _validar_ident(nombre: str, donde: str) -> None:
    if not IDENT.match(nombre):
        raise CatalogoInvalido(f"{donde}: identificador inválido {nombre!r}")


def _cargar() -> Catalogo:
    hechos = {}
    for nombre, h in _leer(HECHOS_YAML).items():
        _validar_ident(nombre, "hechos.yaml")
        for llave in h.get("llaves", {}):
            _validar_ident(llave, f"hecho {nombre}")
        for tipo in h.get("alcance", {}):
            if tipo not in ALCANCES:
                raise CatalogoInvalido(f"hecho {nombre}: alcance desconocido {tipo!r}")
        gran = h.get("granularidad_minima", "dia")
        if gran not in TIEMPOS:
            raise CatalogoInvalido(f"hecho {nombre}: granularidad inválida {gran!r}")
        hechos[nombre] = Hecho(
            nombre=nombre,
            descripcion=h.get("descripcion", ""),
            desde=h["desde"].strip(),
            joins=tuple(h.get("joins", [])),
            filtro=h.get("filtro"),
            fecha=h.get("fecha"),
            granularidad_minima=gran,
            llaves=dict(h.get("llaves", {})),
            alcance=dict(h.get("alcance", {})),
        )

    dimensiones = {}
    for nombre, d in _leer(DIMENSIONES_YAML).items():
        _validar_ident(nombre, "dimensiones.yaml")
        tiempo = d.get("tiempo")
        if tiempo and tiempo not in TIEMPOS:
            raise CatalogoInvalido(f"dimensión {nombre}: tiempo inválido {tiempo!r}")
        if not tiempo and not (d.get("requiere") and d.get("etiqueta")):
            raise CatalogoInvalido(f"dimensión {nombre}: falta `requiere` o `etiqueta`")
        dimensiones[nombre] = Dimension(
            nombre=nombre,
            etiqueta_ui=d.get("nombre", nombre),
            nivel=d.get("nivel", "agregado"),
            tiempo=tiempo,
            requiere=d.get("requiere"),
            join=d.get("join"),
            etiqueta=d.get("etiqueta"),
            clave=d.get("clave"),
        )

    metricas: dict[str, Metrica] = {}
    for area in AREAS:
        datos = _leer(PACKS / area / "metrics.yaml")
        for nombre, m in (datos.get("metricas") or {}).items():
            _validar_ident(nombre, f"packs/{area}")
            if nombre in metricas:
                raise CatalogoInvalido(f"métrica duplicada {nombre!r}")
            if nombre in dimensiones:
                raise CatalogoInvalido(f"{nombre!r} es métrica y dimensión a la vez")
            if ("formula" in m) == ("expr" in m):
                raise CatalogoInvalido(f"métrica {nombre}: usa `expr` (con hecho) o `formula`")
            if "expr" in m and m.get("hecho") not in hechos:
                raise CatalogoInvalido(f"métrica {nombre}: hecho desconocido {m.get('hecho')!r}")
            metricas[nombre] = Metrica(
                nombre=nombre,
                etiqueta_ui=m.get("nombre", nombre),
                descripcion=m.get("descripcion", ""),
                area=area,
                unidad=m["unidad"],
                sensibilidad=Sensibilidad(m.get("sensibilidad", "interno")),
                hecho=m.get("hecho"),
                expr=m.get("expr"),
                formula=m.get("formula"),
            )
    catalogo = Catalogo(hechos=hechos, dimensiones=dimensiones, metricas=metricas)
    # Las fórmulas solo pueden referirse a métricas existentes y sin ciclos.
    for m in metricas.values():
        for c in m.componentes:
            if c not in metricas:
                raise CatalogoInvalido(f"métrica {m.nombre}: componente desconocida {c!r}")
    for m in metricas.values():
        _sin_ciclos(catalogo, m.nombre, ())
    return catalogo


def _sin_ciclos(cat: Catalogo, nombre: str, camino: tuple[str, ...]) -> None:
    if nombre in camino:
        raise CatalogoInvalido(f"ciclo en fórmulas: {' -> '.join((*camino, nombre))}")
    for c in cat.metricas[nombre].componentes:
        _sin_ciclos(cat, c, (*camino, nombre))


@lru_cache
def cargar_catalogo() -> Catalogo:
    return _cargar()
