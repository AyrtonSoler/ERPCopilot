"""Carga los documentos de data/docs al esquema `docs` (`make ingest`).

    uv run python -m backend.rag.ingest                    # e5 (descarga el modelo la 1a vez)
    uv run python -m backend.rag.ingest --embebedor hash   # sin modelos (pruebas)

Es idempotente: recrea las tablas de `docs` y vuelve a cargar todo. Usa la
conexión de administración (`DATABASE_URL`) porque crea extensiones y tablas.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import psycopg

from backend.config import get_settings
from backend.rag.corpus import RAIZ_DOCS, Documento, leer_corpus, linealizar
from backend.rag.embeddings import Embebedor, obtener_embebedor

log = logging.getLogger(__name__)
DOCS_SQL = Path(__file__).resolve().parents[1] / "db" / "docs.sql"


def texto_para_embedding(d: Documento, seccion: str, texto: str) -> str:
    """El vector incluye título y sección: un párrafo suelto ("30 días") no dice de qué trata."""
    return f"{d.meta.titulo}. {seccion}.\n{linealizar(texto)}"


def vector_sql(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def cargar_documentos(
    conn: psycopg.Connection, emb: Embebedor, docs: list[Documento] | None = None
) -> dict[str, int]:
    docs = docs if docs is not None else leer_corpus(RAIZ_DOCS)
    conn.execute(DOCS_SQL.read_text())
    conn.execute("RESET search_path")  # docs.sql lo cambia; la conexión puede seguir en uso
    conteos: dict[str, int] = {}
    for d in docs:
        m = d.meta
        (doc_id,) = conn.execute(
            """INSERT INTO docs.documentos (clave, titulo, areas, sensibilidad, origen, version,
                                            fecha, fuente, archivo, sha256, embebedor, metadatos)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                m.clave,
                m.titulo,
                m.areas,
                m.sensibilidad,
                m.origen,
                m.version,
                m.fecha,
                m.fuente,
                d.archivo,
                d.sha256,
                emb.nombre,
                json.dumps(m.extra, default=str),
            ),
        ).fetchone()
        vectores = emb.pasajes([texto_para_embedding(d, f.seccion, f.texto) for f in d.fragmentos])
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO docs.fragmentos (documento_id, parrafo, seccion, texto, embedding)
                   VALUES (%s, %s, %s, %s, %s::public.vector)""",
                [
                    (doc_id, f.parrafo, f.seccion, f.texto, vector_sql(v))
                    for f, v in zip(d.fragmentos, vectores, strict=True)
                ],
            )
        conteos[m.clave] = len(d.fragmentos)
    return conteos


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Carga los documentos del RAG.")
    ap.add_argument("--embebedor", default=get_settings().rag_embebedor, help="e5 | hash")
    a = ap.parse_args()
    t = time.perf_counter()
    emb = obtener_embebedor(a.embebedor)
    with psycopg.connect(get_settings().database_url) as conn:
        conteos = cargar_documentos(conn, emb)
    for clave, n in conteos.items():
        log.info("  %-16s %3d fragmentos", clave, n)
    log.info(
        "%d documentos, %d fragmentos, embebedor %s, %.1f s",
        len(conteos),
        sum(conteos.values()),
        emb.nombre,
        time.perf_counter() - t,
    )


if __name__ == "__main__":
    main()
