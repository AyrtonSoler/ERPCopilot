"""Catálogo visible para un usuario (base de la herramienta `describir_catalogo`).

Solo lista lo que el rol puede consultar: las métricas de paquetes no
cargados, las confidenciales sin nivel suficiente y las dimensiones de
entidad para el nivel A no aparecen.
"""

from __future__ import annotations

from pydantic import BaseModel

from backend.policy.access import Politicas, Usuario, cargar_politicas
from backend.policy.sensitivity import Sensibilidad
from backend.semantic.catalog import Catalogo, cargar_catalogo


class MetricaVisible(BaseModel):
    nombre: str
    etiqueta: str
    descripcion: str
    area: str
    unidad: str
    dimensiones: list[str]
    foto_a_fecha_de_corte: bool


class CatalogoVisible(BaseModel):
    metricas: list[MetricaVisible]
    dimensiones: dict[str, str]  # nombre -> etiqueta


def catalogo_para(
    usuario: Usuario, *, catalogo: Catalogo | None = None, politicas: Politicas | None = None
) -> CatalogoVisible:
    cat = catalogo or cargar_catalogo()
    pol = politicas or cargar_politicas()
    metricas = []
    usadas: set[str] = set()
    for m in cat.metricas.values():
        accesos = [pol.acceso(usuario, c.area) for c in cat.cerradura(m.nombre)]
        if any(a is None for a in accesos):
            continue
        confidencial = [
            c for c in cat.cerradura(m.nombre) if c.sensibilidad is Sensibilidad.CONFIDENCIAL
        ]
        if confidencial and not all(a.nivel.ve_confidencial for a in accesos):
            continue
        ve_entidades = all(a.nivel.ve_entidades for a in accesos)
        hechos = [cat.hechos[b.hecho] for b in cat.bases(m.nombre)]
        dims = [
            d.nombre
            for d in cat.dimensiones.values()
            if all(d.aplica_a(h) for h in hechos) and (ve_entidades or not d.es_entidad)
        ]
        usadas.update(dims)
        metricas.append(
            MetricaVisible(
                nombre=m.nombre,
                etiqueta=m.etiqueta_ui,
                descripcion=m.descripcion,
                area=m.area,
                unidad=m.unidad,
                dimensiones=dims,
                foto_a_fecha_de_corte=any(h.es_foto for h in hechos),
            )
        )
    dimensiones = {d: cat.dimensiones[d].etiqueta_ui for d in cat.dimensiones if d in usadas}
    return CatalogoVisible(metricas=metricas, dimensiones=dimensiones)
