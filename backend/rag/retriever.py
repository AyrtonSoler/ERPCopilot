"""Recuperación híbrida con permisos: BM25 + vectores → RRF → reranker.

1. **Permisos antes de buscar.** El filtro de colecciones (áreas y
   sensibilidad que el rol puede leer) va en el `WHERE` de las dos búsquedas,
   así un fragmento no permitido nunca es candidato:
   - `publico`: cualquier rol (fichas técnicas e información pública);
   - `interno`: roles con acceso, en cualquier nivel, a alguna de sus áreas
     (`general` cuenta para todos);
   - `confidencial`: roles con nivel T en alguna de sus áreas. Un documento no
     es un agregado, así que el nivel A no basta.
2. **Léxica**: `ts_rank_cd` sobre un `tsvector` en español sin acentos, con
   los términos de la consulta unidos por OR (más cobertura; el ranking premia
   los fragmentos que tienen más términos).
3. **Semántica**: distancia coseno de pgvector con el mismo embebedor con que
   se cargaron los documentos.
4. **Fusión RRF** (k = 60) de las dos listas y **reranker** cross-encoder sobre
   los mejores candidatos. Con reranker, si ni el mejor candidato alcanza el
   umbral se devuelve vacío: es preferible no encontrar nada que citar algo
   que no responde.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import psycopg

from backend.config import get_settings
from backend.policy.access import Nivel, Politicas, Usuario
from backend.rag.corpus import linealizar
from backend.rag.embeddings import obtener_embebedor
from backend.rag.ingest import vector_sql
from backend.rag.reranker import Reordenador, obtener_reordenador

log = logging.getLogger(__name__)

K_RRF = 60
CANDIDATOS = 20  # por cada búsqueda
A_REORDENAR = 12  # mejores de la fusión que pasan al reranker
CONFIG_TS = "docs.es_unaccent"
# El mejor fragmento debe alcanzar el umbral del reranker (RAG_UMBRAL_RERANKER);
# si lo alcanza, se conservan los que queden hasta MARGEN_UMBRAL por debajo.
# Calibrado con el corpus: respuestas relevantes puntúan de 0 a 11 y las
# preguntas sin documento (p. ej. vacaciones) quedan por debajo de -3.
MARGEN_UMBRAL = 2.0


@dataclass(frozen=True)
class Colecciones:
    """Lo que el rol puede leer: se traduce directo a parámetros del WHERE."""

    areas: list[str]  # con cualquier acceso (más 'general')
    areas_confidencial: list[str]  # con nivel T

    def describir(self) -> str:
        return ", ".join(sorted(set(self.areas) - {"general"})) or "ninguna"


def colecciones_para(usuario: Usuario, pol: Politicas) -> Colecciones:
    acceso = pol.rol(usuario).acceso
    return Colecciones(
        areas=["general", *acceso],
        areas_confidencial=[a for a, acc in acceso.items() if acc.nivel is Nivel.TOTAL],
    )


FILTRO = """(d.sensibilidad = 'publico'
             OR (d.sensibilidad = 'interno' AND d.areas && %(areas)s::text[])
             OR (d.sensibilidad = 'confidencial' AND d.areas && %(areas_conf)s::text[]))
            AND (%(area)s::text IS NULL OR %(area)s = ANY (d.areas))"""


@dataclass
class Recuperado:
    id: int
    clave: str
    titulo: str
    origen: str
    sensibilidad: str
    parrafo: int
    seccion: str
    texto: str
    rrf: float = 0.0
    puntaje: float | None = None  # del reranker
    fuentes: list[str] = field(default_factory=list)  # bm25 / vector

    @property
    def cita(self) -> str:
        return f"{self.clave} §{self.parrafo}"


@dataclass
class Resultado:
    fragmentos: list[Recuperado]
    diagnostico: dict[str, Any]


def _embebedor_cargado(conn: psycopg.Connection) -> str | None:
    filas = conn.execute("SELECT DISTINCT embebedor FROM docs.documentos").fetchall()
    if len(filas) > 1:
        raise RuntimeError("documentos cargados con embebedores distintos; corre make ingest")
    return filas[0][0] if filas else None


def buscar(
    conn: psycopg.Connection,
    usuario: Usuario,
    pol: Politicas,
    consulta: str,
    k: int = 5,
    area: str | None = None,
    reordenador: Reordenador | None | bool = True,
) -> Resultado:
    """Fragmentos permitidos más relevantes para `consulta`.

    `reordenador=True` usa el configurado (`RAG_RERANKER`); `None`/`False` lo apaga.
    """
    s = get_settings()
    col = colecciones_para(usuario, pol)
    params: dict[str, Any] = {
        "areas": col.areas,
        "areas_conf": col.areas_confidencial,
        "area": area,
        "q": consulta,
        "n": CANDIDATOS,
    }
    nombre_emb = _embebedor_cargado(conn)
    if nombre_emb is None:
        return Resultado([], {"motivo": "no hay documentos cargados (make ingest)"})
    columnas = """f.id, d.clave, d.titulo, d.origen, d.sensibilidad, f.parrafo, f.seccion,
                  f.texto"""
    lexico = conn.execute(
        f"""WITH q AS (SELECT replace(plainto_tsquery('{CONFIG_TS}', %(q)s)::text,
                                      '&', '|')::tsquery AS q)
            SELECT {columnas}
              FROM docs.fragmentos f JOIN docs.documentos d ON d.id = f.documento_id, q
             WHERE q.q <> ''::tsquery AND f.tsv @@ q.q AND {FILTRO}
             ORDER BY ts_rank_cd(f.tsv, q.q, 1) DESC, f.id
             LIMIT %(n)s""",
        params,
    ).fetchall()
    params["v"] = vector_sql(obtener_embebedor(nombre_emb).consulta(consulta))
    semantico = conn.execute(
        f"""SELECT {columnas}
              FROM docs.fragmentos f JOIN docs.documentos d ON d.id = f.documento_id
             WHERE {FILTRO}
             ORDER BY f.embedding OPERATOR(public.<=>) %(v)s::public.vector, f.id
             LIMIT %(n)s""",
        params,
    ).fetchall()

    fusion: dict[int, Recuperado] = {}
    for fuente, filas in (("bm25", lexico), ("vector", semantico)):
        for rango, f in enumerate(filas, start=1):
            r = fusion.setdefault(f[0], Recuperado(*f))
            r.rrf += 1.0 / (K_RRF + rango)
            r.fuentes.append(fuente)
    candidatos = sorted(fusion.values(), key=lambda r: (-r.rrf, r.id))[:A_REORDENAR]

    if reordenador is True:
        reordenador = obtener_reordenador(s.rag_reranker)
    diag: dict[str, Any] = {
        "embebedor": nombre_emb,
        "bm25": len(lexico),
        "vector": len(semantico),
        "colecciones": col.describir(),
        "reranker": getattr(reordenador, "nombre", None),
    }
    if reordenador and candidatos:
        puntajes = reordenador.puntuar(
            consulta, [f"{c.titulo}. {c.seccion}. {linealizar(c.texto)}" for c in candidatos]
        )
        for c, p in zip(candidatos, puntajes, strict=True):
            c.puntaje = p
        candidatos.sort(key=lambda c: -(c.puntaje or 0.0))
        antes = len(candidatos)
        if (candidatos[0].puntaje or 0.0) < s.rag_umbral_reranker:
            candidatos = []  # ningún fragmento responde: mejor no citar nada
        else:
            piso = s.rag_umbral_reranker - MARGEN_UMBRAL
            candidatos = [c for c in candidatos if (c.puntaje or 0.0) >= piso]
        diag["descartados_por_umbral"] = antes - len(candidatos)
    return Resultado(candidatos[:k], diag)
