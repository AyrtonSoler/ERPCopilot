"""Tablero personal: gráficas y tablas que cada usuario agrega a su inicio.

El usuario lo pide en el chat ("agrega a mi inicio las ventas por CEDIS") o con
el botón "Fijar en inicio" de una respuesta. Se guarda la `ConsultaEstructurada`,
nunca los datos: cada vez que se abre el inicio la consulta se vuelve a
compilar y ejecutar con los permisos vigentes del usuario, así que un widget no
puede mostrar algo que el rol ya no puede ver.

No es una transacción del ERP: no toca pedidos, pagos ni inventario, solo la
configuración del inicio de quien lo pide (tabla `erp.tablero_personal`, con RLS
por usuario). Cada alta y baja queda en la bitácora.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, Field

from backend.db import auditoria
from backend.db.sesion import transaccion_usuario
from backend.policy.access import Usuario
from backend.semantic.executor import ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada, ResultadoConsulta
from backend.tools.base import Contexto, NoEncontrado, herramienta

MAX_WIDGETS = 8

Visual = Literal[
    "auto",
    "barras",
    "barras_horizontales",
    "barras_apiladas",
    "lineas",
    "area",
    "dona",
    "mapa_calor",
    "tabla",
]


class Widget(BaseModel):
    id: str
    titulo: str
    visual: Visual
    consulta: ConsultaEstructurada


class WidgetAgregado(BaseModel):
    """Lo que regresa `agregar_al_tablero`: el widget y lo que mostrará hoy."""

    widget: Widget
    resultado: ResultadoConsulta
    mensaje: str = Field(description="Confirmación para el usuario.")


class WidgetQuitado(BaseModel):
    id: str
    titulo: str
    mensaje: str


def listar(conn: psycopg.Connection, usuario: Usuario) -> list[Widget]:
    with transaccion_usuario(conn, usuario):
        filas = conn.execute(
            "SELECT id, titulo, visual, consulta FROM erp.tablero_personal "
            "WHERE usuario_id = %s ORDER BY creado_en",
            (usuario.id,),
        ).fetchall()
    return [
        Widget(id=str(i), titulo=t, visual=v, consulta=ConsultaEstructurada.model_validate(c))
        for i, t, v, c in filas
    ]


def guardar(
    conn: psycopg.Connection,
    usuario: Usuario,
    titulo: str,
    consulta: ConsultaEstructurada,
    visual: Visual = "auto",
) -> tuple[Widget, ResultadoConsulta]:
    """Valida la consulta con los permisos del usuario y la guarda en su tablero.

    La consulta se ejecuta antes de guardarla: si el rol no puede verla, se
    propaga el mismo rechazo que daría `consultar_metrica` y no se guarda nada.
    Regresa el widget y el resultado de hoy.
    """
    resultado = ejecutar_consulta(conn, consulta, usuario)
    titulo = titulo.strip()[:80] or "Consulta"
    with transaccion_usuario(conn, usuario, solo_lectura=False):
        n = conn.execute(
            "SELECT count(*) FROM erp.tablero_personal WHERE usuario_id = %s", (usuario.id,)
        ).fetchone()[0]
        if n >= MAX_WIDGETS:
            raise ValueError(
                f"Tu inicio ya tiene {MAX_WIDGETS} gráficas. Quita una antes de agregar otra."
            )
        wid = conn.execute(
            """INSERT INTO erp.tablero_personal (usuario_id, titulo, consulta, visual)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (usuario.id, titulo, consulta.model_dump_json(exclude_defaults=True), visual),
        ).fetchone()[0]
    auditoria.registrar(
        conn,
        usuario,
        "tablero",
        herramienta="agregar_al_tablero",
        parametros={
            "titulo": titulo,
            "visual": visual,
            "consulta": consulta.model_dump(mode="json"),
        },
        decision="agregado",
    )
    return Widget(id=str(wid), titulo=titulo, visual=visual, consulta=consulta), resultado


def quitar(conn: psycopg.Connection, usuario: Usuario, *, id: str | None = None,
           titulo: str | None = None) -> Widget:  # fmt: skip
    """Quita un widget propio por id o por título (sin distinguir mayúsculas)."""
    widgets = listar(conn, usuario)
    if id:
        candidatos = [w for w in widgets if w.id == id]
    else:
        buscado = (titulo or "").strip().lower()
        candidatos = [w for w in widgets if w.titulo.lower() == buscado] or [
            w for w in widgets if buscado and buscado in w.titulo.lower()
        ]
    if len(candidatos) != 1:
        raise NoEncontrado(
            "No encontré esa gráfica en tu inicio."
            if not candidatos
            else "Hay varias gráficas con ese nombre; dime cuál quitar."
        )
    w = candidatos[0]
    with transaccion_usuario(conn, usuario, solo_lectura=False):
        conn.execute(
            "DELETE FROM erp.tablero_personal WHERE id = %s AND usuario_id = %s",
            (UUID(w.id), usuario.id),
        )
    auditoria.registrar(
        conn, usuario, "tablero", herramienta="quitar_del_tablero",
        parametros={"id": w.id, "titulo": w.titulo}, decision="quitado",
    )  # fmt: skip
    return w


@herramienta("agregar_al_tablero", area=None)
def agregar_al_tablero(
    ctx: Contexto,
    titulo: Annotated[str, Field(max_length=80, description="Título corto para su inicio.")],
    consulta: Annotated[
        ConsultaEstructurada, Field(description="La misma consulta de consultar_metrica.")
    ],
    visual: Annotated[
        Visual,
        Field(
            description="Tipo de gráfica. 'auto' elige según los datos; usa otro solo si el "
            "usuario lo pide (p. ej. 'como dona', 'en tabla')."
        ),
    ] = "auto",
) -> WidgetAgregado:
    """Agrega una gráfica o tabla al inicio del usuario. Úsala solo cuando el usuario
    pida agregar, fijar o poner algo en su inicio o tablero. Guarda la consulta (no
    los datos): el inicio la vuelve a ejecutar con sus permisos cada vez que se abre."""
    w, r = guardar(ctx.conn, ctx.usuario, titulo, consulta, visual)
    return WidgetAgregado(widget=w, resultado=r, mensaje=f"Agregué «{w.titulo}» a tu inicio.")


@herramienta("quitar_del_tablero", area=None)
def quitar_del_tablero(
    ctx: Contexto,
    titulo: Annotated[
        str, Field(max_length=80, description="Título (o parte) de la gráfica a quitar.")
    ],
) -> WidgetQuitado:
    """Quita una gráfica o tabla del inicio del usuario, por su título."""
    w = quitar(ctx.conn, ctx.usuario, titulo=titulo)
    return WidgetQuitado(id=w.id, titulo=w.titulo, mensaje=f"Quité «{w.titulo}» de tu inicio.")
