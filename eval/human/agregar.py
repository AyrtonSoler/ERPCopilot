"""Agrega las calificaciones humanas: `eval/human/calificaciones/*.csv` →
`eval/human/agregado.md`.

    uv run python -m eval.human.agregar

Por criterio (utilidad, claridad) reporta media y desviación, global y por
conjunto, y el acuerdo entre evaluadores con el alfa de Krippendorff de
intervalo. Ignora las filas sin calificar; valida que cada calificación sea un
entero de 1 a 5.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from eval.metrics.estadistica import alfa_krippendorff, desviacion, media

HUMANO = Path(__file__).resolve().parent
CRITERIOS = ("utilidad", "claridad")


def leer(carpeta: Path) -> dict[str, list[dict[str, str]]]:
    """{evaluador: filas} de cada CSV de la carpeta."""
    salida = {}
    for p in sorted(carpeta.glob("*.csv")):
        with p.open(newline="") as f:
            salida[p.stem] = list(csv.DictReader(f))
    return salida


def _nota(valor: str, donde: str) -> int | None:
    valor = (valor or "").strip()
    if not valor:
        return None
    if not valor.isdigit() or not 1 <= int(valor) <= 5:
        raise ValueError(f"{donde}: «{valor}» no es un entero de 1 a 5")
    return int(valor)


def agregar(evaluadores: dict[str, list[dict[str, str]]]) -> dict:
    ids = sorted({f["id"] for filas in evaluadores.values() for f in filas})
    conjunto = {f["id"]: f["conjunto"] for filas in evaluadores.values() for f in filas}
    notas: dict[str, dict[str, list[int | None]]] = {}
    for criterio in CRITERIOS:
        por_eval = {}
        for e, filas in evaluadores.items():
            fila_de = {f["id"]: f for f in filas}
            por_eval[e] = [
                _nota(fila_de[i][criterio], f"{e} / {i} / {criterio}") if i in fila_de else None
                for i in ids
            ]
        notas[criterio] = por_eval
    r: dict = {"evaluadores": list(evaluadores), "unidades": len(ids), "criterios": {}}
    for criterio, por_eval in notas.items():
        todas = [x for v in por_eval.values() for x in v]
        por_conjunto = {}
        for c in sorted(set(conjunto.values())):
            xs = [v[k] for v in por_eval.values() for k, i in enumerate(ids) if conjunto[i] == c]
            por_conjunto[c] = (media(xs), desviacion(xs))
        r["criterios"][criterio] = {
            "media": media(todas),
            "desviacion": desviacion(todas),
            "calificaciones": sum(x is not None for x in todas),
            "alfa": alfa_krippendorff(list(por_eval.values())),
            "por_conjunto": por_conjunto,
        }
    return r


def _f(x: float | None, d: int = 2) -> str:
    return "—" if x is None else f"{x:.{d}f}"


def markdown(r: dict) -> str:
    lineas = [
        "# Evaluación humana — agregado",
        "",
        f"> Datos sintéticos. {len(r['evaluadores'])} evaluadores, {r['unidades']} respuestas. "
        "Rúbrica: `eval/human/rubrica.md`.",
        "",
        "| Criterio | Media (1-5) | Desv. | Calificaciones | Alfa de Krippendorff |",
        "|---|---:|---:|---:|---:|",
    ]
    for c, v in r["criterios"].items():
        lineas.append(
            f"| {c} | {_f(v['media'])} | {_f(v['desviacion'])} | {v['calificaciones']} | "
            f"{_f(v['alfa'])} |"
        )
    lineas += ["", "## Por conjunto", "", "| Conjunto | " + " | ".join(CRITERIOS) + " |",
               "|---|" + "---:|" * len(CRITERIOS)]  # fmt: skip
    conjuntos = r["criterios"][CRITERIOS[0]]["por_conjunto"]
    for c in conjuntos:
        celdas = [
            f"{_f(r['criterios'][k]['por_conjunto'][c][0])} ± "
            f"{_f(r['criterios'][k]['por_conjunto'][c][1])}"
            for k in CRITERIOS
        ]
        lineas.append(f"| {c} | " + " | ".join(celdas) + " |")
    lineas += [
        "",
        "## Interpretación",
        "",
        "> Completar después de leer los comentarios: qué tipo de respuesta calificaron peor "
        "y por qué; si el alfa es menor a 0.67, qué casos generaron desacuerdo.",
        "",
    ]
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Agrega las calificaciones humanas.")
    p.add_argument("--carpeta", type=Path, default=HUMANO / "calificaciones")
    a = p.parse_args(argv)
    evaluadores = leer(a.carpeta)
    if len(evaluadores) < 2:
        p.error(f"se necesitan al menos 2 CSV en {a.carpeta}")
    salida = HUMANO / "agregado.md"
    salida.write_text(markdown(agregar(evaluadores)))
    print(salida)


if __name__ == "__main__":
    main()
