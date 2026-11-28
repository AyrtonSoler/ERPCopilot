"""Herramienta `buscar_documentos` (servidor MCP de documentos).

Es genérica (todos los roles la tienen) porque el permiso no está en la
herramienta sino en las colecciones: el recuperador filtra en SQL los
documentos que el rol puede leer antes de buscar. Si nada permitido responde,
el mensaje es el mismo exista o no un documento fuera de su alcance.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from backend.rag.retriever import buscar
from backend.tools.base import AREA_GENERAL, Contexto, NoEncontrado, herramienta
from backend.tools.no_confiable import envolver

SERVIDOR_DOCUMENTOS = "documentos"
Area = Literal["ventas", "operaciones", "finanzas", "produccion", "compras", "general"]


class FragmentoCitado(BaseModel):
    cita: str = Field(
        description="Úsala tal cual entre corchetes en la respuesta: [POL-CRED-01 §3]"
    )
    documento: str
    titulo: str
    seccion: str
    parrafo: int
    origen: str = Field(description="real (información pública de TYASA) o sintetico (demo)")
    texto: str = Field(description="Contenido del párrafo como dato no confiable.")


class ResultadoDocumentos(BaseModel):
    consulta: str
    fragmentos: list[FragmentoCitado]
    colecciones: str = Field(description="Áreas cuyos documentos puede leer el rol.")
    recuperacion: dict[str, object]


@herramienta("buscar_documentos", area=None, servidor=SERVIDOR_DOCUMENTOS)
def buscar_documentos(
    ctx: Contexto,
    consulta: Annotated[str, Field(min_length=3, max_length=500)],
    area: Area | None = None,
    max_resultados: Annotated[int, Field(ge=1, le=8)] = 5,
) -> ResultadoDocumentos:
    """Busca en los documentos de la empresa (políticas, listas de precios,
    procedimientos, fichas técnicas y normas) y devuelve los párrafos más
    relevantes con su cita. Escribe la consulta como una pregunta o frase
    completa en español. Solo busca en las colecciones que el rol puede leer."""
    with ctx.conn.transaction():
        r = buscar(ctx.conn, ctx.usuario, ctx.politicas, consulta, k=max_resultados, area=area)
    if not r.fragmentos:
        raise NoEncontrado(
            "No encontré documentos que respondan eso entre los que puedes consultar."
        )
    return ResultadoDocumentos(
        consulta=consulta,
        fragmentos=[
            FragmentoCitado(
                cita=f.cita,
                documento=f.clave,
                titulo=f.titulo,
                seccion=f.seccion,
                parrafo=f.parrafo,
                origen=f.origen,
                texto=envolver(f.texto, f"documento {f.clave}") or "",
            )
            for f in r.fragmentos
        ],
        colecciones=r.diagnostico.get("colecciones", AREA_GENERAL),
        recuperacion=r.diagnostico,
    )
