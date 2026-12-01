"""Tablero de inicio: indicadores clave según el rol.

Se arma con la capa semántica, igual que las respuestas del copiloto: el rol
solo ve los indicadores que su nivel le permite y, con nivel P, ya limitados
a su alcance. Un indicador prohibido simplemente no aparece.
"""

from __future__ import annotations

import psycopg
from pydantic import BaseModel

from backend.policy.access import PermisoDenegado, Usuario
from backend.semantic.compiler import ConsultaInvalida
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada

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


class Inicio(BaseModel):
    usuario: str
    rol: str
    fecha_corte: str
    tarjetas: list[Tarjeta]
    datos_sinteticos: bool = True


def _valor(conn, usuario, metrica, periodo):
    q = ConsultaEstructurada(metricas=[metrica], periodo={"relativo": periodo} if periodo else None)
    r = ejecutar_consulta(conn, q, usuario)
    v = r.filas[0][metrica] if r.filas else None
    return r, (float(v) if v is not None else None)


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
    return Inicio(usuario=usuario.nombre, rol=rol_nombre, fecha_corte=corte, tarjetas=tarjetas)
