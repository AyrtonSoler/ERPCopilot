"""Convierte resultados de herramientas en eventos para la interfaz.

Las tablas y gráficas se arman en código a partir del resultado de la capa
semántica, no las dibuja el modelo. Así lo que ve el usuario es exactamente lo
que devolvió la base, y el botón "ver consulta" muestra el SQL que lo produjo.
"""

from __future__ import annotations

import re
from typing import Any

from backend.copilot.eventos import (
    ColumnaTabla,
    EventoAclaracion,
    EventoEnlace,
    EventoFuentes,
    EventoGrafica,
    EventoTabla,
    EventoTransaccion,
    FragmentoFuente,
)
from backend.tools.ejecucion import ResultadoHerramienta
from backend.tools.no_confiable import ETIQUETA

TIEMPOS = {"dia", "semana", "mes", "trimestre", "anio"}
MAX_FILAS_GRAFICA = 60
MAX_SERIES = 8
ENVOLTURA = re.compile(rf"^<{ETIQUETA}[^>]*>(.*)</{ETIQUETA}>$", re.S)


def sin_envoltura(texto: str) -> tuple[str, bool]:
    """Texto interior de <dato_no_confiable> y si la etiqueta traía alerta."""
    m = ENVOLTURA.match(texto)
    if not m:
        return texto, False
    return m.group(1), 'alerta="' in texto[: texto.find(">")]


def eventos_de_resultado(id_llamada: str, r: ResultadoHerramienta) -> list[Any]:
    """Eventos de UI derivados de una llamada a herramienta."""
    if not r.ok:
        if r.codigo == "aclaracion" and r.candidatos:
            return [EventoAclaracion(mensaje=r.mensaje or "", candidatos=r.candidatos)]
        return []
    d = r.datos or {}
    if r.herramienta == "consultar_metrica":
        tabla = tabla_de_consulta(id_llamada, d)
        eventos: list[Any] = [tabla]
        opcion = grafica_de_tabla(tabla)
        if opcion:
            eventos.append(EventoGrafica(id=id_llamada, opcion=opcion))
        return eventos
    if r.herramienta == "buscar_documentos":
        fragmentos = []
        for f in d.get("fragmentos", []):
            texto, sospechoso = sin_envoltura(f["texto"])
            fragmentos.append(
                FragmentoFuente(
                    cita=f["cita"], documento=f["documento"], titulo=f["titulo"],
                    seccion=f["seccion"], origen=f["origen"], texto=texto, sospechoso=sospechoso,
                )
            )  # fmt: skip
        return [EventoFuentes(id=id_llamada, fragmentos=fragmentos)] if fragmentos else []
    if r.herramienta == "navegar_a":
        return [
            EventoEnlace(
                titulo=d["titulo"], ruta=d["ruta"], pantalla=d["pantalla"], filtros=d["filtros"]
            )
        ]
    if isinstance(d, dict) and d.get("requiere_aprobacion"):
        return [
            EventoTransaccion(
                id=d["id"],
                tipo_transaccion=d["tipo"],
                resumen=d["resumen"],
                detalle=d["detalle"],
                validaciones=d["validaciones"],
                ejecutable=d["ejecutable"],
                mensaje=d["mensaje"],
            )
        ]
    return []


def tabla_de_consulta(id_llamada: str, d: dict[str, Any]) -> EventoTabla:
    columnas = [ColumnaTabla(**c) for c in d["columnas"]]
    metricas = [c.etiqueta for c in columnas if c.tipo == "metrica"]
    dims = [c.etiqueta.lower() for c in columnas if c.tipo == "dimension"]
    titulo = ", ".join(metricas) + (" por " + " y ".join(dims) if dims else "")
    return EventoTabla(
        id=id_llamada,
        titulo=titulo,
        columnas=columnas,
        filas=d["filas"],
        periodo=d["periodo"]["descripcion"],
        fecha_corte=str(d["fecha_corte"]),
        alcance_aplicado=d.get("alcance_aplicado"),
        advertencias=d.get("advertencias", []),
        truncado=d.get("truncado", False),
        sql=d.get("sql", ""),
        parametros=d.get("parametros", []),
    )


def _ordenados(valores: list[Any]) -> list[Any]:
    vistos: list[Any] = []
    for v in valores:
        if v not in vistos:
            vistos.append(v)
    return vistos


def grafica_de_tabla(t: EventoTabla) -> dict[str, Any] | None:
    """Opción de ECharts para la tabla, o None si no conviene graficar.

    - 1 dimensión de tiempo: líneas (una serie por métrica).
    - 1 dimensión categórica: barras (una serie por métrica).
    - 2 dimensiones: eje X = la de tiempo (o la primera) y una serie por cada
      valor de la otra, con la primera métrica.
    """
    dims = [c for c in t.columnas if c.tipo == "dimension"]
    mets = [c for c in t.columnas if c.tipo == "metrica"]
    if not mets or not dims or len(dims) > 2 or not 2 <= len(t.filas) <= MAX_FILAS_GRAFICA:
        return None
    if len(dims) == 1:
        x = dims[0]
        tipo = "line" if x.nombre in TIEMPOS else "bar"
        categorias = [f.get(x.nombre) for f in t.filas]
        unidades = _ordenados([m.unidad for m in mets])[:2]
        series = [
            {
                "name": m.etiqueta,
                "type": tipo,
                "data": [f.get(m.nombre) for f in t.filas],
                "yAxisIndex": unidades.index(m.unidad) if m.unidad in unidades else 0,
            }
            for m in mets
            if m.unidad in unidades
        ]
        ejes_y = [{"type": "value", "name": u or ""} for u in unidades]
    else:
        tiempo = [d for d in dims if d.nombre in TIEMPOS]
        x = tiempo[0] if tiempo else dims[0]
        serie = dims[1] if x is dims[0] else dims[0]
        m = mets[0]
        categorias = sorted(_ordenados([f.get(x.nombre) for f in t.filas]), key=str)
        grupos = _ordenados([f.get(serie.nombre) for f in t.filas])
        if len(grupos) > MAX_SERIES:
            return None
        tipo = "line" if x.nombre in TIEMPOS and len(categorias) > 4 else "bar"
        valores = {(f.get(serie.nombre), f.get(x.nombre)): f.get(m.nombre) for f in t.filas}
        series = [
            {"name": str(g), "type": tipo, "data": [valores.get((g, c)) for c in categorias]}
            for g in grupos
        ]
        ejes_y = [{"type": "value", "name": m.unidad or ""}]
    return {
        "title": {"text": t.titulo, "subtext": t.periodo},
        "tooltip": {"trigger": "axis"},
        "legend": {"top": "bottom"},
        "xAxis": {"type": "category", "data": categorias, "name": x.etiqueta},
        "yAxis": ejes_y,
        "series": series,
    }
