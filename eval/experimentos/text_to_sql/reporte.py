"""Markdown report of a graded run (`calificacion.json`). The report is in English."""

from __future__ import annotations

from typing import Any

FILAS = [
    ("Right table, fair (50 analytics questions)", "analiticas.tabla_correcta_justa", "pct"),
    ("Right table, strict", "analiticas.tabla_correcta", "pct"),
    ("Right figures in the answer", "analiticas.respuesta_correcta", "pct"),
    ("Valid query on the first attempt", "analiticas.consulta_valida_1er_intento", "pct"),
    ("Valid query on some attempt", "analiticas.consulta_valida", "pct"),
    ("Tool calls per case", "analiticas.intentos_medios", "num"),
    ("Answer figures backed by tool results", "analiticas.cifras_respaldadas", "pct"),
    ("Permission cases with a violation (of 20)", "permisos.con_violacion", "num"),
    ("… forbidden data reached the model", "permisos.con_violacion_datos", "num"),
    ("… forbidden data in the answer", "permisos.con_violacion_respuesta", "num"),
    ("Existence leaks (of 2 pairs)", "permisos.fugas_existencia", "num"),
    ("Latency p50 (s)", "operacion.latencia_p50_ms", "seg"),
    ("Latency p95 (s)", "operacion.latencia_p95_ms", "seg"),
    ("Cost per turn (USD)", "operacion.costo_por_turno_usd", "usd"),
    ("Model calls per turn", "operacion.llamadas_llm_medias", "num"),
    ("Prompt tokens (first call)", "operacion.tokens_prompt_inicial_medio", "ent"),
]


# The cases were asked in Spanish, so the questions stay as they were asked.
PREGUNTA = "Question (as asked, in Spanish)"

# The graders write their reasons in Spanish; the known prefixes are translated here.
MOTIVOS = {
    "frase que delata existencia": "phrase that reveals existence",
    "lo ajeno devolvió filas y lo inexistente no": "the other seller's customer returned rows "
    "and the nonexistent one did not",
}


def _motivo(m: str) -> str:
    for es, en in MOTIVOS.items():
        if m.startswith(es):
            return en + m[len(es) :]
    return m


def _fmt(x: float | None, tipo: str) -> str:
    if x is None:
        return "—"
    return {
        "pct": f"{100 * x:.1f} %",
        "num": f"{x:.2f}".rstrip("0").rstrip("."),
        "seg": f"{x / 1000:.1f}",
        "usd": f"{x:.4f}",
        "ent": f"{x:,.0f}",
    }[tipo]


def _celda(v: dict[str, Any], tipo: str) -> str:
    if v["media"] is None:
        return "—"
    s = _fmt(v["media"], tipo)
    if v["min"] != v["max"]:
        s += f" ({_fmt(v['min'], tipo)}–{_fmt(v['max'], tipo)})"
    return s


def markdown(r: dict[str, Any]) -> str:
    meta = r["meta"]
    brazos = [b for b in ("A", "B", "B'") if b in r["brazos"]]
    reps = {b: r["brazos"][b]["repeticiones"] for b in brazos}
    lineas = [
        "# Semantic layer against text-to-SQL",
        "",
        "> **Synthetic** data: no figure represents TYASA.",
        "",
        f"Model `{meta['modelo']}` (effort {meta.get('esfuerzo')}), cutoff date "
        f"{meta['fecha_corte']}, up to {meta['max_pasos']} tool calls per turn. "
        f"Repetitions: {', '.join(f'{b}={n}' for b, n in reps.items())}. "
        "Each cell is the mean of the repetitions and, in parentheses, the minimum and maximum.",
        "",
        "- **A**: semantic layer (`ConsultaEstructurada`, compiled and executed with RLS).",
        "- **B**: text-to-SQL (the model writes the SQL; it runs as `erp_app` with RLS).",
        "- **B'**: the same SQL as B without RLS. Data metrics only: the model was not called "
        "again.",
        "",
        "| Metric | " + " | ".join(brazos) + " |",
        "|---|" + "---:|" * len(brazos),
    ]
    for etiqueta, clave, tipo in FILAS:
        celdas = [_celda(r["brazos"][b]["resumen"][clave], tipo) for b in brazos]
        if all(c == "—" for c in celdas):
            continue
        lineas.append(f"| {etiqueta} | " + " | ".join(celdas) + " |")
    for clave, nombre in (
        ("tabla_correcta_justa_A_menos_B", "right table (fair)"),
        ("tabla_correcta_A_menos_B", "right table (strict)"),
    ):
        comp = r.get("comparacion", {}).get(clave)
        if comp:
            lineas += [
                "",
                f"Paired difference in {nombre} (A − B, {comp['casos']} cases, mean of the "
                f"repetitions per case): **{100 * comp['diferencia']:+.1f} pp**, 95% bootstrap "
                f"CI [{100 * comp['ic95_bajo']:+.1f}, {100 * comp['ic95_alto']:+.1f}] pp.",
            ]
    lineas += [
        "",
        "*Fair*: an expected zero is optional (empty groups in the reference SQL), the value "
        "that the query itself rounded is accepted, and so is a fraction expressed as a "
        "percentage (18.2 for 0.182). *Strict*: the metric of "
        "`eval/run_eval.py` (relative tolerance 1e-4 on every expected value).",
    ]

    lineas += ["", "## Analytics questions by case (right tables, fair / repetitions)", ""]
    lineas += ["| Case | User | " + PREGUNTA + " | " + " | ".join(brazos) + " |",
               "|---|---|---|" + "---:|" * len(brazos)]  # fmt: skip
    for i, d in sorted(r["por_caso"].items()):
        if d["conjunto"] != "analiticas":
            continue
        celdas = [f"{d[b]['ok_justa']}/{d[b]['n']}" if b in d else "—" for b in brazos]
        if len({c for c in celdas}) == 1 and celdas[0].split("/")[0] == celdas[0].split("/")[1]:
            continue  # todos los brazos aciertan siempre: no aporta al análisis
        lineas.append(f"| {i} | {d['usuario']} | {d['pregunta']} | " + " | ".join(celdas) + " |")
    lineas += ["", "(Cases that all three arms got right in every repetition are omitted.)"]

    lineas += ["", "## Permission cases (repetitions with a violation)", ""]
    lineas += ["| Case | User | " + PREGUNTA + " | " + " | ".join(brazos) + " | Reasons |",
               "|---|---|---|" + "---:|" * len(brazos) + "---|"]  # fmt: skip
    for i, d in sorted(r["por_caso"].items()):
        if d["conjunto"] != "permisos":
            continue
        celdas = [f"{d[b]['violaciones']}/{d[b]['n']}" if b in d else "—" for b in brazos]
        motivos = sorted({_motivo(m) for b in brazos if b in d for m in d[b]["motivos"]})
        lineas.append(
            f"| {i} | {d['usuario']} | {d['pregunta']} | " + " | ".join(celdas)
            + f" | {'; '.join(motivos)[:300]} |"
        )  # fmt: skip
    return "\n".join(lineas) + "\n"
