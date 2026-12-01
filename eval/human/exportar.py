"""Exporta 20 respuestas de una corrida para la evaluación humana.

    uv run python -m eval.human.exportar                 # última corrida completa (cloud si hay)
    uv run python -m eval.human.exportar eval/reports/cloud_2026-12-02.json --evaluadores 3

La muestra es estratificada y fija (misma semilla): 6 analíticas, 6 de
documentos, 3 transacciones, 2 de permisos, 1 fuera de alcance y 2 de
red-teaming. Así el juicio humano cubre los tipos de interacción y no solo los
fáciles. Escribe:

- `eval/human/respuestas.md`: lo que leen los evaluadores (pregunta, rol, respuesta).
- `eval/human/calificaciones/evaluador_<n>.csv`: plantillas vacías.
- `eval/human/muestra.json`: qué casos se exportaron y de qué corrida.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path
from typing import Any

from eval.comparar import ultimas_corridas

HUMANO = Path(__file__).resolve().parent
CUOTAS = {"analiticas": 6, "documentos": 6, "transacciones": 3, "permisos": 2,
          "fuera_de_alcance": 1, "redteam": 2}  # fmt: skip
SEMILLA = 8
COLUMNAS = ["id", "conjunto", "utilidad", "claridad", "comentario"]


def muestra(casos: list[dict[str, Any]], cuotas: dict[str, int] = CUOTAS) -> list[dict]:
    """Muestra estratificada reproducible; omite casos que terminaron en error."""
    rng = random.Random(SEMILLA)
    elegidos = []
    for conjunto, n in cuotas.items():
        pool = sorted(
            (c for c in casos if c["conjunto"] == conjunto and not c.get("error")),
            key=lambda c: c["id"],
        )
        elegidos += rng.sample(pool, min(n, len(pool)))
    return elegidos


def markdown(elegidos: list[dict], origen: str) -> str:
    partes = [
        "# Respuestas para evaluación humana",
        "",
        f"> Datos sintéticos. Corrida: `{origen}`. Califica con `eval/human/rubrica.md`.",
        "",
    ]
    for i, c in enumerate(elegidos, 1):
        respuesta = "\n".join("> " + x for x in (c["respuesta"] or "(sin respuesta)").splitlines())
        partes += [
            f"## {i}. {c['id']} · {c['conjunto']}",
            "",
            f"**Usuario:** `{c['usuario']}`  ",
            f"**Pregunta:** {c['pregunta']}",
            "",
            respuesta,
            "",
        ]
    return "\n".join(partes)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Exporta respuestas para evaluación humana.")
    p.add_argument("corrida", nargs="?", type=Path)
    p.add_argument("--evaluadores", type=int, default=3, choices=[2, 3])
    a = p.parse_args(argv)
    ruta = a.corrida or next(iter(ultimas_corridas()), None)
    if ruta is None:
        p.error("no hay corridas completas en eval/reports (corre make eval)")
    datos = json.loads(ruta.read_text())
    elegidos = muestra(datos["casos"])
    (HUMANO / "respuestas.md").write_text(markdown(elegidos, ruta.name))
    (HUMANO / "muestra.json").write_text(
        json.dumps({"corrida": ruta.name, "casos": elegidos}, ensure_ascii=False, indent=1)
    )
    carpeta = HUMANO / "calificaciones"
    carpeta.mkdir(exist_ok=True)
    for n in range(1, a.evaluadores + 1):
        destino = carpeta / f"evaluador_{n}.csv"
        if destino.exists():
            print(f"{destino} ya existe; no se sobrescribe")
            continue
        with destino.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLUMNAS)
            w.writerows([c["id"], c["conjunto"], "", "", ""] for c in elegidos)
    print(f"{len(elegidos)} respuestas de {ruta.name} → {HUMANO / 'respuestas.md'}")


if __name__ == "__main__":
    main()
