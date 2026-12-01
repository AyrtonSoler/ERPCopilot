"""Exporta el contrato OpenAPI de la API a docs/openapi.json (`make openapi`)."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import TypeAdapter

from backend.app.main import crear_app
from backend.copilot.eventos import Evento

DESTINO = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def esquema() -> dict:
    doc = crear_app().openapi()
    # Los eventos SSE no son respuestas JSON; se publican como esquema aparte.
    doc.setdefault("components", {}).setdefault("schemas", {})["EventoChat"] = TypeAdapter(
        Evento
    ).json_schema(ref_template="#/components/schemas/{model}")
    defs = doc["components"]["schemas"]["EventoChat"].pop("$defs", {})
    doc["components"]["schemas"].update(defs)
    return doc


if __name__ == "__main__":
    DESTINO.write_text(json.dumps(esquema(), ensure_ascii=False, indent=2) + "\n")
    print(f"escrito {DESTINO}")
