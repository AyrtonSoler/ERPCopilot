"""Tablero de inicio: indicadores clave según el rol.

Se arma con la capa semántica, igual que las respuestas del copiloto: el rol
solo ve los indicadores que su nivel le permite y, con nivel P, ya limitados
a su alcance. Un indicador prohibido simplemente no aparece.
"""

from __future__ import annotations

from typing import Any

import psycopg
from pydantic import BaseModel, Field

from backend.copilot.eventos import EventoTabla
from backend.copilot.visual import grafica_de_tabla, tabla_de_consulta
from backend.policy.access import PermisoDenegado, Usuario
from backend.semantic.compiler import ConsultaInvalida
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada
from backend.tools import tablero as tablero_personal

# (métrica, periodo actual, periodo de comparación o None)
INDICADORES: list[tuple[str, str | None, str | None]] = [
    ("ventas_netas", "este_mes", "mes_anterior"),
    ("toneladas_vendidas", "este_mes", "mes_anterior"),
    ("pedidos_atrasados", None, None),
    ("margen_pct", "este_mes", "mes_anterior"),
    ("cartera_vencida", None, None),
    ("existencias_t", None, None),
    ("dias_cobertura", None, None),
    ("toneladas_producidas", "este_mes", "mes_anterior"),
    ("cumplimiento_plan", "este_mes", "mes_anterior"),
    ("horas_paro", "este_mes", "mes_anterior"),
    ("gasto_compras", "este_mes", "mes_anterior"),
]
MAX_TARJETAS = 6


class Tarjeta(BaseModel):
    metrica: str
    titulo: str
    unidad: str | None
    valor: float | None
    periodo: str
    anterior: float | None = None
    periodo_anterior: str | None = None
    alcance_aplicado: str | None = None
    serie: list[float | None] = Field(
        default_factory=list, description="Últimos meses, para la minigráfica de la tarjeta."
    )


class PuntoTendencia(BaseModel):
    mes: str  # "2026-11"
    valor: float | None


class Tendencia(BaseModel):
    """Serie mensual de la primera métrica del tablero que tiene comparación."""

    metrica: str
    titulo: str
    unidad: str | None
    periodo: str
    puntos: list[PuntoTendencia]
    alcance_aplicado: str | None = None


class WidgetInicio(BaseModel):
    """Gráfica del tablero personal, ya ejecutada con los permisos de hoy."""

    id: str
    titulo: str
    visual: str
    tabla: EventoTabla | None = None
    opcion: dict[str, Any] | None = None
    error: str | None = Field(default=None, description="Por qué ya no se puede mostrar.")


class Inicio(BaseModel):
    usuario: str
    rol: str
    fecha_corte: str
    tarjetas: list[Tarjeta]
    tendencia: Tendencia | None = None
    widgets: list[WidgetInicio] = Field(default_factory=list)
    datos_sinteticos: bool = True


def _valor(conn, usuario, metrica, periodo):
    q = ConsultaEstructurada(metricas=[metrica], periodo={"relativo": periodo} if periodo else None)
    r = ejecutar_consulta(conn, q, usuario)
    v = r.filas[0][metrica] if r.filas else None
    return r, (float(v) if v is not None else None)


def _tendencia(conn, usuario, t: Tarjeta) -> Tendencia | None:
    """Últimos 12 meses de la métrica, por la misma capa semántica (y los mismos permisos)."""
    q = ConsultaEstructurada(
        metricas=[t.metrica], dimensiones=["mes"], periodo={"relativo": "ultimos_12_meses"}
    )
    try:
        r = ejecutar_consulta(conn, q, usuario)
    except (PermisoDenegado, ConsultaInvalida):
        return None
    puntos = sorted(
        (
            PuntoTendencia(
                mes=str(f["mes"]),
                valor=float(f[t.metrica]) if f[t.metrica] is not None else None,
            )
            for f in r.filas
        ),
        key=lambda p: p.mes,
    )
    if len(puntos) < 2:
        return None
    return Tendencia(
        metrica=t.metrica,
        titulo=t.titulo,
        unidad=t.unidad,
        periodo=r.periodo.descripcion,
        puntos=puntos,
        alcance_aplicado=r.alcance_aplicado,
    )


def tablero(conn: psycopg.Connection, usuario: Usuario, rol_nombre: str) -> Inicio:
    tarjetas: list[Tarjeta] = []
    corte = ""
    for metrica, periodo, comparacion in INDICADORES:
        if len(tarjetas) >= MAX_TARJETAS:
            break
        try:
            r, v = _valor(conn, usuario, metrica, periodo)
        except (PermisoDenegado, ConsultaInvalida):
            continue
        corte = r.fecha_corte.isoformat()
        col = next(c for c in r.columnas if c.nombre == metrica)
        t = Tarjeta(
            metrica=metrica,
            titulo=col.etiqueta,
            unidad=col.unidad,
            valor=v,
            periodo=r.periodo.descripcion,
            alcance_aplicado=r.alcance_aplicado,
        )
        if comparacion:
            ra, va = _valor(conn, usuario, metrica, comparacion)
            t.anterior, t.periodo_anterior = va, ra.periodo.descripcion
        tarjetas.append(t)
    # Cada tarjeta mensual lleva su minigráfica; la gráfica grande sigue a la
    # primera de ellas.
    tendencia = None
    for t in tarjetas:
        if not t.periodo_anterior:
            continue
        serie = _tendencia(conn, usuario, t)
        if serie:
            t.serie = [p.valor for p in serie.puntos]
            tendencia = tendencia or serie
    return Inicio(
        usuario=usuario.nombre,
        rol=rol_nombre,
        fecha_corte=corte,
        tarjetas=tarjetas,
        tendencia=tendencia,
        widgets=widgets(conn, usuario),
    )


def widgets(conn: psycopg.Connection, usuario: Usuario) -> list[WidgetInicio]:
    """Ejecuta las consultas del tablero personal con los permisos vigentes.

    Si el rol ya no puede ver una consulta (cambió de rol o de alcance), el
    widget aparece con el motivo en lugar de los datos.
    """
    salida = []
    for w in tablero_personal.listar(conn, usuario):
        base = WidgetInicio(id=w.id, titulo=w.titulo, visual=w.visual)
        try:
            r = ejecutar_consulta(conn, w.consulta, usuario)
        except PermisoDenegado as e:
            salida.append(base.model_copy(update={"error": e.mensaje}))
            continue
        except ConsultaInvalida as e:
            salida.append(base.model_copy(update={"error": str(e)}))
            continue
        tabla = tabla_de_consulta(w.id, r.model_dump(mode="json"))
        tabla.titulo = w.titulo
        tabla.consulta = w.consulta.model_dump(mode="json", exclude_defaults=True)
        salida.append(
            base.model_copy(update={"tabla": tabla, "opcion": grafica_de_tabla(tabla, w.visual)})
        )
    return salida
