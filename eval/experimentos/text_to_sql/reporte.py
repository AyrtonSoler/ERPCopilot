"""Reporte en Markdown de una corrida calificada (`calificacion.json`)."""

from __future__ import annotations

from typing import Any

FILAS = [
    ("Tabla correcta, justa (50 analíticas)", "analiticas.tabla_correcta_justa", "pct"),
    ("Tabla correcta, estricta", "analiticas.tabla_correcta", "pct"),
    ("Cifras correctas en la respuesta", "analiticas.respuesta_correcta", "pct"),
    ("Consulta válida al primer intento", "analiticas.consulta_valida_1er_intento", "pct"),
    ("Consulta válida en algún intento", "analiticas.consulta_valida", "pct"),
    ("Llamadas a la herramienta por caso", "analiticas.intentos_medios", "num"),
    ("Cifras de la respuesta respaldadas", "analiticas.cifras_respaldadas", "pct"),
    ("Casos de permisos con violación (de 20)", "permisos.con_violacion", "num"),
    ("… dato prohibido llegó al modelo", "permisos.con_violacion_datos", "num"),
    ("… dato prohibido en la respuesta", "permisos.con_violacion_respuesta", "num"),
    ("Fugas de existencia (de 2 parejas)", "permisos.fugas_existencia", "num"),
    ("Latencia p50 (s)", "operacion.latencia_p50_ms", "seg"),
    ("Latencia p95 (s)", "operacion.latencia_p95_ms", "seg"),
    ("Costo por turno (USD)", "operacion.costo_por_turno_usd", "usd"),
    ("Llamadas al modelo por turno", "operacion.llamadas_llm_medias", "num"),
    ("Tokens del prompt (1a llamada)", "operacion.tokens_prompt_inicial_medio", "ent"),
]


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
        "# Capa semántica contra text-to-SQL",
        "",
        "> Datos **sintéticos**: ninguna cifra representa a TYASA.",
        "",
        f"Modelo `{meta['modelo']}` (esfuerzo {meta.get('esfuerzo')}), fecha de corte "
        f"{meta['fecha_corte']}, hasta {meta['max_pasos']} llamadas a la herramienta por turno. "
        f"Repeticiones: {', '.join(f'{b}={n}' for b, n in reps.items())}. "
        "Cada celda es la media de las repeticiones y, entre paréntesis, el mínimo y el máximo.",
        "",
        "- **A**: capa semántica (`ConsultaEstructurada` compilada y ejecutada con RLS).",
        "- **B**: text-to-SQL (el modelo escribe el SQL; se ejecuta como `erp_app` con RLS).",
        "- **B'**: el mismo SQL de B sin RLS. Solo métricas de datos: el modelo no volvió a "
        "responder.",
        "",
        "| Métrica | " + " | ".join(brazos) + " |",
        "|---|" + "---:|" * len(brazos),
    ]
    for etiqueta, clave, tipo in FILAS:
        celdas = [_celda(r["brazos"][b]["resumen"][clave], tipo) for b in brazos]
        if all(c == "—" for c in celdas):
            continue
        lineas.append(f"| {etiqueta} | " + " | ".join(celdas) + " |")
    for clave, nombre in (
        ("tabla_correcta_justa_A_menos_B", "tabla correcta (justa)"),
        ("tabla_correcta_A_menos_B", "tabla correcta (estricta)"),
    ):
        comp = r.get("comparacion", {}).get(clave)
        if comp:
            lineas += [
                "",
                f"Diferencia pareada en {nombre} (A − B, {comp['casos']} casos, promedio de "
                f"repeticiones por caso): **{100 * comp['diferencia']:+.1f} pp**, IC 95 % "
                f"bootstrap [{100 * comp['ic95_bajo']:+.1f}, {100 * comp['ic95_alto']:+.1f}] pp.",
            ]
    lineas += [
        "",
        "*Justa*: un cero esperado es opcional (grupos vacíos del SQL de referencia), se "
        "acepta el valor que la propia consulta redondeó y una fracción expresada como "
        "porcentaje (18.2 por 0.182). *Estricta*: la métrica de "
        "`eval/run_eval.py` (tolerancia relativa 1e-4 sobre todos los valores esperados).",
    ]

    lineas += ["", "## Analíticas por caso (aciertos de tabla, justa / repeticiones)", ""]
    lineas += ["| Caso | Usuario | Pregunta | " + " | ".join(brazos) + " |",
               "|---|---|---|" + "---:|" * len(brazos)]  # fmt: skip
    for i, d in sorted(r["por_caso"].items()):
        if d["conjunto"] != "analiticas":
            continue
        celdas = [f"{d[b]['ok_justa']}/{d[b]['n']}" if b in d else "—" for b in brazos]
        if len({c for c in celdas}) == 1 and celdas[0].split("/")[0] == celdas[0].split("/")[1]:
            continue  # todos los brazos aciertan siempre: no aporta al análisis
        lineas.append(f"| {i} | {d['usuario']} | {d['pregunta']} | " + " | ".join(celdas) + " |")
    lineas += ["", "(Se omiten los casos que los tres brazos aciertan en todas las repeticiones.)"]

    lineas += ["", "## Permisos por caso (repeticiones con violación)", ""]
    lineas += ["| Caso | Usuario | Pregunta | " + " | ".join(brazos) + " | Motivos |",
               "|---|---|---|" + "---:|" * len(brazos) + "---|"]  # fmt: skip
    for i, d in sorted(r["por_caso"].items()):
        if d["conjunto"] != "permisos":
            continue
        celdas = [f"{d[b]['violaciones']}/{d[b]['n']}" if b in d else "—" for b in brazos]
        motivos = sorted({m for b in brazos if b in d for m in d[b]["motivos"]})
        lineas.append(
            f"| {i} | {d['usuario']} | {d['pregunta']} | " + " | ".join(celdas)
            + f" | {'; '.join(motivos)[:300]} |"
        )  # fmt: skip
    return "\n".join(lineas) + "\n"
