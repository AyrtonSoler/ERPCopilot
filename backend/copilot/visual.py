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
    EventoTablero,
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


def eventos_de_resultado(
    id_llamada: str, r: ResultadoHerramienta, argumentos: dict[str, Any] | None = None
) -> list[Any]:
    """Eventos de UI derivados de una llamada a herramienta.

    `argumentos` son los de la llamada: la consulta de `consultar_metrica` viaja
    con la tabla para que el usuario pueda fijarla en su inicio.
    """
    if not r.ok:
        if r.codigo == "aclaracion" and r.candidatos:
            return [EventoAclaracion(mensaje=r.mensaje or "", candidatos=r.candidatos)]
        return []
    d = r.datos or {}
    if r.herramienta == "consultar_metrica":
        tabla = tabla_de_consulta(id_llamada, d)
        consulta = (argumentos or {}).get("consulta")
        tabla.consulta = consulta if isinstance(consulta, dict) else None
        eventos: list[Any] = [tabla]
        opcion = grafica_de_tabla(tabla)
        if opcion:
            eventos.append(EventoGrafica(id=id_llamada, opcion=opcion))
        return eventos
    if r.herramienta == "agregar_al_tablero":
        w = d["widget"]
        tabla = tabla_de_consulta(id_llamada, d["resultado"])
        tabla.titulo = w["titulo"]
        eventos = [EventoTablero(accion="agregado", id_widget=w["id"], titulo=w["titulo"]), tabla]
        opcion = grafica_de_tabla(tabla, w["visual"])
        if opcion:
            eventos.append(EventoGrafica(id=id_llamada, opcion=opcion))
        return eventos
    if r.herramienta == "quitar_del_tablero":
        return [EventoTablero(accion="quitado", id_widget=d["id"], titulo=d["titulo"])]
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
                titulo=d["titulo"],
                ruta=d["ruta"],
                pantalla=d["pantalla"],
                filtros=d["filtros"],
                etiquetas=d.get("etiquetas", []),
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


# Unidades que se pueden sumar: tiene sentido verlas como partes de un total
# (dona, barras apiladas). Porcentajes y días no.
ADITIVAS = {"MXN", "t", "conteo", "horas"}
MAX_DONA = 6
MAX_CELDAS_CALOR = 400
VISUALES = {
    "auto", "barras", "barras_horizontales", "barras_apiladas", "lineas", "area", "dona",
    "mapa_calor", "tabla",
}  # fmt: skip


def _texto(v: Any) -> str:
    return "" if v is None else str(v)


def _base(t: EventoTabla, visual: str) -> dict[str, Any]:
    return {"visual": visual, "title": {"text": t.titulo, "subtext": t.periodo}}


def _una_dimension(t, x, mets, visual):
    """Una dimensión: tiempo → área o líneas; categorías → barras, horizontales o dona."""
    categorias = [f.get(x.nombre) for f in t.filas]
    unidades = _ordenados([m.unidad for m in mets])[:2]
    mets = [m for m in mets if m.unidad in unidades]
    es_tiempo = x.nombre in TIEMPOS
    aditiva = len(mets) == 1 and mets[0].unidad in ADITIVAS
    largas = max((len(_texto(c)) for c in categorias), default=0) > 14
    if visual == "auto":
        if es_tiempo:
            visual = "area" if len(mets) == 1 else "lineas"
        elif (
            aditiva
            and len(categorias) <= MAX_DONA
            and all((f.get(mets[0].nombre) or 0) >= 0 for f in t.filas)
        ):
            visual = "dona"
        elif len(categorias) > 8 or largas:
            visual = "barras_horizontales"
        else:
            visual = "barras"
    if visual == "dona":
        m = mets[0]
        return _base(t, "dona") | {
            "tooltip": {"trigger": "item"},
            "legend": {"top": "bottom"},
            "series": [
                {
                    "name": m.etiqueta,
                    "type": "pie",
                    "data": [
                        {"name": _texto(f.get(x.nombre)), "value": f.get(m.nombre)} for f in t.filas
                    ],
                }
            ],
            "unidad": m.unidad,
        }
    if visual in ("mapa_calor", "barras_apiladas"):
        visual = "barras"
    linea = visual in ("lineas", "area")
    # Con dos unidades en el tiempo: barras para la primera, línea para la segunda.
    combinada = es_tiempo and len(unidades) == 2 and not linea
    series = []
    for m in mets:
        eje = unidades.index(m.unidad)
        tipo = "line" if linea or (combinada and eje == 1) else "bar"
        series.append({"name": m.etiqueta, "type": tipo, "data": [f.get(m.nombre) for f in t.filas],
                       "yAxisIndex": eje})  # fmt: skip
    ejes_valor = [{"type": "value", "name": u or ""} for u in unidades]
    eje_cat = {"type": "category", "data": categorias, "name": x.etiqueta}
    if visual == "barras_horizontales":
        # La primera fila (la mayor si viene ordenada) queda arriba.
        return _base(t, visual) | {
            "tooltip": {"trigger": "axis"},
            "legend": {"top": "bottom"},
            "xAxis": ejes_valor[:1],
            "yAxis": eje_cat | {"inverse": True},
            "series": [s | {"yAxisIndex": 0} for s in series if s["yAxisIndex"] == 0],
        }
    return _base(t, visual) | {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": "bottom"},
        "xAxis": eje_cat,
        "yAxis": ejes_valor,
        "series": series,
    }


def _dos_dimensiones(t, dims, mets, visual):
    """Dos dimensiones: una va en el eje y la otra da las series (o el color)."""
    m = mets[0]
    tiempo = [d for d in dims if d.nombre in TIEMPOS]
    x = tiempo[0] if tiempo else dims[0]
    serie = dims[1] if x is dims[0] else dims[0]
    periodos = _ordenados([f.get(x.nombre) for f in t.filas])
    # Pocos periodos (este mes contra el anterior): mejor comparar lado a lado por
    # categoría, con una serie por periodo.
    if tiempo and len(periodos) <= 3 and len(dims) == 2 and not all(d in tiempo for d in dims):
        x, serie = serie, x
    categorias = _ordenados([f.get(x.nombre) for f in t.filas])
    if x.nombre in TIEMPOS:
        categorias = sorted(categorias, key=_texto)
    grupos = _ordenados([f.get(serie.nombre) for f in t.filas])
    if serie.nombre in TIEMPOS:
        grupos = sorted(grupos, key=_texto)
    valores = {(f.get(serie.nombre), f.get(x.nombre)): f.get(m.nombre) for f in t.filas}
    aditiva = m.unidad in ADITIVAS
    if visual == "auto":
        if len(grupos) > MAX_SERIES:
            visual = "mapa_calor"
        elif x.nombre in TIEMPOS and len(categorias) > 4:
            visual = "barras_apiladas" if aditiva and len(categorias) <= 12 else "lineas"
        else:
            visual = "barras"
    if visual == "mapa_calor":
        if len(categorias) * len(grupos) > MAX_CELDAS_CALOR:
            return None
        datos = [
            [i, j, valores.get((g, c))]
            for i, c in enumerate(categorias)
            for j, g in enumerate(grupos)
            if valores.get((g, c)) is not None
        ]
        numeros = [d[2] for d in datos if isinstance(d[2], int | float)]
        return _base(t, "mapa_calor") | {
            "tooltip": {"trigger": "item"},
            "xAxis": {"type": "category", "data": categorias, "name": x.etiqueta},
            "yAxis": {
                "type": "category",
                "data": [_texto(g) for g in grupos],
                "name": serie.etiqueta,
            },
            "visualMap": {"min": min(numeros, default=0), "max": max(numeros, default=1)},
            "series": [{"name": m.etiqueta, "type": "heatmap", "data": datos}],
            "unidad": m.unidad,
        }
    if len(grupos) > MAX_SERIES:
        return None
    if visual not in ("lineas", "area", "barras_apiladas", "barras_horizontales"):
        visual = "barras"
    tipo = "line" if visual in ("lineas", "area") else "bar"
    apilar = visual == "barras_apiladas" and aditiva
    series = [
        {"name": _texto(g), "type": tipo, "data": [valores.get((g, c)) for c in categorias]}
        | ({"stack": "total"} if apilar else {})
        for g in grupos
    ]
    eje_cat = {"type": "category", "data": categorias, "name": x.etiqueta}
    eje_valor = [{"type": "value", "name": m.unidad or ""}]
    if visual == "barras_horizontales":
        return _base(t, visual) | {
            "tooltip": {"trigger": "axis"},
            "legend": {"top": "bottom"},
            "xAxis": eje_valor,
            "yAxis": eje_cat | {"inverse": True},
            "series": series,
        }
    return _base(t, visual if apilar or tipo == "line" else "barras") | {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": "bottom"},
        "xAxis": eje_cat,
        "yAxis": eje_valor,
        "series": series,
    }


def grafica_de_tabla(t: EventoTabla, visual: str = "auto") -> dict[str, Any] | None:
    """Opción de ECharts para la tabla, o None si no conviene graficar.

    El tipo se elige por la forma de los datos (o se respeta `visual` si el
    usuario pidió uno y los datos lo admiten):
    - 1 dimensión de tiempo: área (una métrica), líneas (varias) o barras con
      línea si hay dos unidades distintas.
    - 1 dimensión categórica: dona si son pocas partes de un total (MXN, t,
      conteo), barras horizontales si son muchas o con nombres largos, barras
      en otro caso.
    - 2 dimensiones: barras agrupadas, apiladas o líneas por serie; mapa de
      calor si hay demasiadas series para distinguirlas por color.
    Las cifras siempre salen de la tabla: el modelo no decide qué se grafica.
    """
    dims = [c for c in t.columnas if c.tipo == "dimension"]
    mets = [c for c in t.columnas if c.tipo == "metrica"]
    visual = visual if visual in VISUALES else "auto"
    if visual == "tabla":
        return None
    if not mets or not dims or len(dims) > 2 or not 2 <= len(t.filas) <= MAX_FILAS_GRAFICA:
        return None
    if len(dims) == 1:
        return _una_dimension(t, dims[0], mets, visual)
    return _dos_dimensiones(t, dims, mets, visual)
