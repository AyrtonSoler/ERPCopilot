"""Gráficas del post (PNG estático, en inglés) a partir de `calificacion.json`.

    uv run --group experimentos python -m eval.experimentos.text_to_sql.graficas \
        --etiqueta sonnet_2026-12-18 --salida docs/writeups/img

Colores: las tres primeras ranuras categóricas de la paleta validada del skill
de visualización (pasan todos los pares, también con daltonismo). Naranja y
aguamarina no llegan a 3:1 sobre blanco, así que cada barra lleva su valor
como etiqueta directa en tinta de texto. Una escala por gráfica; latencia y
costo van en paneles separados. El bigote de cada barra va del mínimo al
máximo de las repeticiones; el costo se separa por estado de la caché de prompts
(la primera repetición escribe la caché, las demás la leen). Los permisos van en
una tabla del post: casi todo es cero y una gráfica no diría nada.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from eval.experimentos.text_to_sql.calificar import RESULTADOS  # noqa: E402

COLOR = {"A": "#257de0", "B": "#f47230", "B'": "#00b894"}
NOMBRE = {
    "A": "A · semantic layer",
    "B": "B · text-to-SQL (RLS on)",
    "B'": "B′ · same SQL, RLS off",
}
TEXTO, TEXTO_2, REJILLA = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "axes.edgecolor": REJILLA,
        "axes.labelcolor": TEXTO_2,
        "xtick.color": TEXTO_2,
        "ytick.color": TEXTO_2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "figure.dpi": 200,
    }
)


def _valor(r, brazo, clave):
    return r["brazos"].get(brazo, {}).get("resumen", {}).get(clave, {})


def _barras(ax, grupos, brazos, r, fmt, escala=1.0, tope=None):
    """Barras agrupadas por métrica; bigote mínimo-máximo; valor encima."""
    ancho = 0.8 / len(brazos)
    alto = tope or max(
        (_valor(r, b, c).get("max") or 0) * escala for b in brazos for _, c in grupos
    )
    for j, b in enumerate(brazos):
        for i, (_, clave) in enumerate(grupos):
            v = _valor(r, b, clave)
            if not v or v.get("media") is None:
                continue
            x = i + (j - (len(brazos) - 1) / 2) * ancho
            m = v["media"] * escala
            ax.bar(x, m, width=ancho * 0.92, color=COLOR[b], edgecolor="white", linewidth=1.5,
                   label=NOMBRE[b] if i == 0 else None, zorder=2)  # fmt: skip
            if v["min"] != v["max"]:
                ax.vlines(x, v["min"] * escala, v["max"] * escala, color=TEXTO, linewidth=1.2,
                          zorder=3)  # fmt: skip
            ax.text(x, max(m, v["max"] * escala) + alto * 0.015, fmt(m), ha="center",
                    va="bottom", fontsize=9, color=TEXTO)  # fmt: skip
    ax.set_xticks(range(len(grupos)), [g for g, _ in grupos])
    ax.yaxis.grid(True, color=REJILLA, linewidth=0.8, zorder=0)
    ax.tick_params(axis="both", length=0)
    if tope:
        ax.set_ylim(0, tope)


def exactitud(r, destino: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 4.2))
    grupos = [
        ("Right table\n(fair)", "analiticas.tabla_correcta_justa"),
        ("Right table\n(strict)", "analiticas.tabla_correcta"),
        ("Right figures\nin the answer", "analiticas.respuesta_correcta"),
        ("Valid query on\nfirst attempt", "analiticas.consulta_valida_1er_intento"),
    ]
    _barras(ax, grupos, ["A", "B", "B'"], r, lambda m: f"{m:.0f}%", escala=100, tope=112)
    ax.set_ylabel("% of the 50 analytics questions")
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_title("Accuracy on 50 analytics questions (Sonnet, mean of 3 runs)", loc="left",
                 color=TEXTO, fontsize=12)  # fmt: skip
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3,
              fontsize=9)  # fmt: skip
    fig.tight_layout()
    ruta = destino / "accuracy.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def costo_por_cache(trazas: list[dict]) -> dict[str, dict[str, float]]:
    """Costo medio por turno de cada brazo: primera repetición (caché fría) y las demás."""
    d: dict[str, dict[str, list[float]]] = {}
    for t in trazas:
        if t["brazo"] not in ("A", "B"):
            continue
        clave = "fria" if t["repeticion"] == 1 else "caliente"
        d.setdefault(t["brazo"], {}).setdefault(clave, []).append(t["uso"]["costo_usd"])
    return {b: {k: sum(v) / len(v) for k, v in g.items()} for b, g in d.items()}


def operacion(r, trazas: list[dict], destino: Path) -> Path:
    fig, (izq, der) = plt.subplots(1, 2, figsize=(8, 3.6))
    _barras(izq, [("p50", "operacion.latencia_p50_ms"), ("p95", "operacion.latencia_p95_ms")],
            ["A", "B"], r, lambda m: f"{m:.1f} s", escala=1 / 1000)  # fmt: skip
    izq.set_title("Latency per turn (s)", loc="left", color=TEXTO, fontsize=11)
    izq.set_ylim(0, izq.get_ylim()[1] * 1.15)

    costo = costo_por_cache(trazas)
    grupos = [
        ("First run\n(prompt cache cold)", "fria"),
        ("Runs 2–3\n(prompt cache warm)", "caliente"),
    ]
    ancho = 0.4
    tope = max(v for g in costo.values() for v in g.values())
    for j, b in enumerate(["A", "B"]):
        for i, (_, clave) in enumerate(grupos):
            x = i + (j - 0.5) * ancho
            v = costo[b][clave] * 100
            der.bar(x, v, width=ancho * 0.92, color=COLOR[b], edgecolor="white", linewidth=1.5,
                    zorder=2)  # fmt: skip
            der.text(x, v + tope * 100 * 0.015, f"{v:.2f}¢", ha="center", va="bottom",
                     fontsize=9, color=TEXTO)  # fmt: skip
    der.set_xticks(range(len(grupos)), [g for g, _ in grupos])
    der.yaxis.grid(True, color=REJILLA, linewidth=0.8, zorder=0)
    der.tick_params(axis="both", length=0)
    der.set_ylim(0, tope * 100 * 1.15)
    der.set_title("Cost per turn (US cents)", loc="left", color=TEXTO, fontsize=11)

    fig.legend(*izq.get_legend_handles_labels(), frameon=False, loc="lower center", ncol=2,
               fontsize=9)  # fmt: skip
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    ruta = destino / "latency_cost.png"
    fig.savefig(ruta, facecolor="white")
    plt.close(fig)
    return ruta


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--etiqueta", required=True)
    p.add_argument("--salida", required=True)
    a = p.parse_args(argv)
    carpeta = RESULTADOS / a.etiqueta
    r = json.loads((carpeta / "calificacion.json").read_text())
    with gzip.open(carpeta / "trazas.jsonl.gz", "rt", encoding="utf-8") as f:
        trazas = [json.loads(linea) for linea in f]
    destino = Path(a.salida)
    destino.mkdir(parents=True, exist_ok=True)
    print(exactitud(r, destino))
    print(operacion(r, trazas, destino))


if __name__ == "__main__":
    main()
