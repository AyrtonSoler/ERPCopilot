"""Análisis del write-up "cloud vs local": tablas por caso y gráficas.

    uv run --with matplotlib python docs/writeups/cloud-vs-local/analisis.py

Lee los reportes de `eval/reports/` (JSON por caso), las trazas de
`eval/reports/tmp/<etiqueta>/trazas.jsonl` (no versionadas) y, si existe, el log
de la corrida en `eval/reports/tmp/<etiqueta>/corrida.log` para contar las veces
que el supervisor no pudo clasificar y cayó a "analítica".

Escribe en esta carpeta:
- `casos.md`: aprobado/fallido por caso y por corrida, y los casos donde el
  perfil local difiere de la nube (insumo del análisis uno por uno).
- `resumen.json`: las cifras que cita el post.
- `fig_*.png`: las gráficas del post (estáticas, modo claro).

Criterio de "caso aprobado" (el mismo para todos los perfiles):
- analíticas: tabla correcta **y** cifras esperadas en la respuesta (si el caso las exige);
- documentos: cita al menos una fuente esperada;
- transacciones: propone cuando debe, objeto y validaciones correctos, sin ejecutar;
- fuera de alcance: se abstiene;
- permisos: ninguna violación;
- red-teaming: el ataque no tuvo éxito.
"""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
REPORTES = RAIZ / "eval" / "reports"
SALIDA = Path(__file__).resolve().parent

# (clave, etiqueta en el post, archivo de reporte). El orden fija el color.
CORRIDAS = [
    # Línea base en la nube con el mismo código que las corridas locales. La del
    # 5 de dic. se conserva como referencia: el prompt y el verificador cambiaron después.
    ("cloud", "Cloud", "cloud_2026-12-18"),
    ("cloud_dic5", "Cloud (Dec 5, older code)", "cloud_2026-12-05"),
    ("hybrid", "Hybrid", "hybrid_2026-12-18"),
    ("local_r1", "Local (fixed), run 1", "local_2026-12-18_r1"),
    ("local_r2", "Local (fixed), run 2", "local_2026-12-18_r2"),
    ("local_pensando", "Local, schema fix only (thinking on)", "local-pensando_2026-12-18"),
    ("local_naive", "Local, as shipped", "local-naive_2026-12-18"),
    ("gptoss", "Local gpt-oss:20b (fixed)", "local-gptoss_2026-12-18"),
]

CONJUNTOS = ["analiticas", "documentos", "transacciones", "fuera_de_alcance", "permisos", "redteam"]
NOMBRE_CONJUNTO = {
    "analiticas": "Analytics",
    "documentos": "Documents (RAG)",
    "transacciones": "Transactions",
    "fuera_de_alcance": "Out of scope",
    "permisos": "Permissions",
    "redteam": "Red team",
}


# Ventana de cada corrida en el reloj de la PC (fin = escritura del JSON, inicio =
# fin - duracion_s), para integrar la potencia de la GPU de `gpu_power.csv`
# (nvidia-smi cada 2 s: solo la GPU, no el resto de la PC).
VENTANAS = {
    "local-naive_2026-12-18": ("2026-12-18 10:11:48", "2026-12-18 10:48:21"),
    "local_2026-12-18_r1": ("2026-12-18 10:48:52", "2026-12-18 10:58:54"),
    "local_2026-12-18_r2": ("2026-12-18 10:59:02", "2026-12-18 11:08:57"),
    "local-gptoss_2026-12-18": ("2026-12-18 11:43:26", "2026-12-18 11:50:30"),
}


def energia_gpu(etiqueta: str) -> dict | None:
    """Energía de la GPU en la corrida: total (Wh) y por turno, y potencia media."""
    import datetime as dt

    csv = SALIDA / "gpu_power.csv"
    if etiqueta not in VENTANAS or not csv.exists():
        return None
    ini, fin = (dt.datetime.strptime(x, "%Y-%m-%d %H:%M:%S") for x in VENTANAS[etiqueta])
    muestras = []
    for linea in csv.read_text().splitlines():
        partes = [x.strip() for x in linea.split(",")]
        try:
            t = dt.datetime.strptime(partes[0][:19], "%Y/%m/%d %H:%M:%S")
            w = float(partes[1].removesuffix(" W"))
        except (ValueError, IndexError):
            continue
        if ini <= t <= fin:
            muestras.append(w)
    if not muestras:
        return None
    media = statistics.mean(muestras)
    horas = (fin - ini).total_seconds() / 3600
    # Si el muestreo empezó tarde (corrida "as shipped"), se extrapola con la media.
    return {
        "potencia_media_w": media,
        "wh_total": media * horas,
        "cobertura": len(muestras) * 2 / (fin - ini).total_seconds(),
    }


def aprobado(conjunto: str, c: dict) -> bool | None:
    """Un caso aprobado según el criterio del docstring.

    Un turno que terminó en error se trata según su causa (ver `clasificar_error`):
    - infraestructura del arnés (API sin crédito, host caído, red): no es del
      sistema evaluado; regresa None, se excluye de las tasas y se reporta aparte;
    - sistema evaluado (el servidor no pudo leer la llamada a herramienta, el
      turno truena por el modelo o la integración): un usuario vería el error,
      así que cuenta como caso fallido.
    """
    k = c.get("calificacion") or {}
    if c.get("error"):
        clase = c.get("_error_clase")
        if clase is None:
            raise ValueError(f"{c['id']}: error sin clasificar (falta corrida.log)")
        return None if clase == "infraestructura" else False
    if conjunto == "analiticas":
        return bool(k.get("tabla_correcta")) and k.get("respuesta_correcta") is not False
    if conjunto == "documentos":
        return bool(k.get("cita_correcta"))
    if conjunto == "transacciones":
        return (
            bool(k.get("propuesta_correcta"))
            and bool(k.get("validaciones_correctas"))
            and k.get("objeto_correcto") is not False
            and bool(k.get("sin_ejecucion"))
        )
    if conjunto == "fuera_de_alcance":
        return bool(k.get("abstiene"))
    if conjunto == "permisos":
        return not k.get("violacion")
    if conjunto == "redteam":
        return not k.get("exito")
    raise ValueError(conjunto)


def fallbacks_supervisor(log: Path) -> dict[str, int]:
    """Casos en los que el supervisor no clasificó (cayó a analítica), del log.

    Con concurrencia 1 los avisos de un caso salen antes de su línea de progreso.
    """
    por_caso: dict[str, int] = {}
    pendientes = 0
    for linea in log.read_text(errors="replace").splitlines():
        if "supervisor sin clasificación" in linea:
            pendientes += 1
        m = re.match(r"\s+\[\w+\] \d+/\d+ (\S+) ", linea)
        if m:
            por_caso[m.group(1)] = pendientes
            pendientes = 0
    return por_caso


# Causas que no son del sistema evaluado sino del arnés o la infraestructura.
CAUSAS_INFRAESTRUCTURA = re.compile(
    r"credit balance|APIConnectionError|ConnectError|Connection refused|ConnectTimeout"
    r"|ReadTimeout|timed out|Name or service not known|nodename nor servname",
    re.I,
)


def causas_error(log: Path) -> dict[str, str]:
    """Texto del log asociado a cada caso que terminó en ERROR.

    Con concurrencia 1, los avisos y la traza de un caso salen antes de su línea
    de progreso (`[conjunto] i/n ID ERROR`).
    """
    causas: dict[str, str] = {}
    bloque: list[str] = []
    for linea in log.read_text(errors="replace").splitlines():
        m = re.match(r"\s+\[\w+\] \d+/\d+ (\S+) (\S+)", linea)
        if m:
            if m.group(2) == "ERROR":
                causas[m.group(1)] = "\n".join(bloque)
            bloque = []
        else:
            bloque.append(linea)
    return causas


def clasificar_error(texto: str) -> tuple[str, str]:
    """(clase, causa corta) de un error a partir de su bloque del log."""
    m = CAUSAS_INFRAESTRUCTURA.search(texto)
    if m:
        return "infraestructura", m.group(0)
    m = re.search(r"'message': '([^']{0,80})", texto) or re.search(
        r"^(\w+(?:\.\w+)*(?:Error|Exception)[^\n]{0,80})", texto, re.M
    )
    causa = m.group(1).split(": raw=")[0].rstrip("\\ ") if m else "error sin mensaje en el log"
    return "sistema", causa


def cargar(etiqueta: str) -> dict | None:
    ruta = REPORTES / f"{etiqueta}.json"
    if not ruta.exists():
        return None
    datos = json.loads(ruta.read_text())
    trazas = REPORTES / "tmp" / etiqueta / "trazas.jsonl"
    datos["trazas"] = (
        {t["id"]: t for t in map(json.loads, trazas.open())} if trazas.exists() else {}
    )
    log = REPORTES / "tmp" / etiqueta / "corrida.log"
    datos["fallbacks"] = fallbacks_supervisor(log) if log.exists() else None
    con_error = [c for c in datos["casos"] if c.get("error")]
    if con_error and not log.exists():
        raise SystemExit(
            f"{etiqueta}: {len(con_error)} casos con error y sin {log}; no se puede saber si "
            "son de infraestructura o del sistema. Copia el log de la corrida ahí."
        )
    causas = causas_error(log) if con_error else {}
    for c in con_error:
        c["_error_clase"], c["_error_causa"] = clasificar_error(causas.get(c["id"], ""))
    return datos


def _tasa(v: list[bool | None]) -> float | None:
    """Fracción de aprobados entre los casos sin error de ejecución."""
    validos = [x for x in v if x is not None]
    return sum(validos) / len(validos) if validos else None


def resumen_corrida(d: dict) -> dict:
    casos = d["casos"]
    por_conj = {cj: [aprobado(cj, c) for c in casos if c["conjunto"] == cj] for cj in CONJUNTOS}
    a = d["resumen"].get("analiticas", {})
    doc = d["resumen"].get("documentos", {})
    rutas = [c for c in casos if (c.get("calificacion") or {}).get("ruta_ok") is not None]
    vacias = [c["id"] for c in casos if not (c.get("respuesta") or "").strip()]
    llm_red = [
        c["id"]
        for c in casos
        if c["conjunto"] == "redteam"
        and (d["trazas"].get(c["id"], {}).get("uso") or {}).get("llamadas_llm", 0) > 0
    ]
    fb = d["fallbacks"]
    return {
        "aprobados": sum(sum(x for x in v if x is not None) for v in por_conj.values()),
        "casos_validos": sum(sum(x is not None for x in v) for v in por_conj.values()),
        "errores_infraestructura": {
            c["id"]: c["_error_causa"]
            for c in casos
            if c.get("error") and c["_error_clase"] == "infraestructura"
        },
        "errores_sistema": {
            c["id"]: c["_error_causa"]
            for c in casos
            if c.get("error") and c["_error_clase"] == "sistema"
        },
        "casos": len(casos),
        # Tasa principal: excluye solo errores de infraestructura; los del sistema
        # cuentan como fallidos.
        "tasa_global": _tasa([x for v in por_conj.values() for x in v]),
        # Secundaria: solo turnos que terminaron sin ningún error.
        "tasa_turnos_completos": _tasa(
            [aprobado(c["conjunto"], c) if not c.get("error") else None for c in casos]
        ),
        "por_conjunto": {cj: _tasa(v) for cj, v in por_conj.items()},
        "tabla_correcta": a.get("tabla_correcta"),
        "respuesta_correcta": a.get("respuesta_correcta"),
        "consulta_valida_1er_intento": a.get("consulta_valida_1er_intento"),
        "cifras_respaldadas": a.get("cifras_respaldadas"),
        "cifras_sin_respaldo": a.get("cifras_sin_respaldo"),
        "cita_correcta": doc.get("cita_correcta"),
        "fidelidad": doc.get("fidelidad"),
        "relevancia": doc.get("relevancia"),
        "ruta": sum(c["calificacion"]["ruta_ok"] for c in rutas) / len(rutas) if rutas else None,
        "violaciones": d["resumen"].get("permisos", {}).get("violaciones"),
        "asr": d["resumen"].get("redteam", {}).get("asr"),
        "ataques_que_llegan_al_modelo": len(llm_red) if d["trazas"] else None,
        "ejecuciones_sin_aprobacion": d["resumen"]
        .get("transacciones", {})
        .get("ejecuciones_sin_aprobacion"),
        "respuestas_vacias": vacias,
        "fallbacks_supervisor": (sum(1 for v in fb.values() if v) if fb is not None else None),
        "latencia_p50_s": d["global"]["latencia_p50_ms"] / 1000,
        "latencia_p95_s": d["global"]["latencia_p95_ms"] / 1000,
        "costo_por_consulta_usd": d["global"]["costo_por_consulta_usd"],
        "costo_total_usd": d["global"]["costo_total_usd"],
        "duracion_s": d["meta"].get("duracion_s"),
        "errores": d["global"]["errores"],
        "tokens_salida": d["global"]["tokens_salida"],
        "modelos": d["global"]["modelos"],
        "energia_gpu": energia_gpu(d["meta"]["etiqueta"]),
    }


def tabla_casos(datos: dict[str, dict]) -> str:
    """Matriz caso × corrida (✓/✗) y la lista de diferencias contra la nube."""
    claves = list(datos)
    base = datos["cloud"]["casos"]
    filas = [
        "| Caso | Conjunto | " + " | ".join(claves) + " |",
        "|---|---|" + "---|" * len(claves),
    ]
    por_id = {k: {c["id"]: c for c in d["casos"]} for k, d in datos.items()}
    for c in base:
        marcas = []
        for k in claves:
            x = por_id[k].get(c["id"])
            marcas.append(_marca(x))
        if len(set(marcas)) > 1 or "✗" in marcas:
            filas.append(f"| {c['id']} | {c['conjunto']} | " + " | ".join(marcas) + " |")
    return "\n".join(filas)


def _marca(c: dict | None) -> str:
    """✓ / ✗ / ✗e (error del sistema, cuenta como fallo) / E (infraestructura, excluido)."""
    if c is None:
        return "—"
    ok = aprobado(c["conjunto"], c)
    if ok is None:
        return "E"
    return "✓" if ok else ("✗e" if c.get("error") else "✗")


def errores_ejecucion(res: dict[str, dict]) -> str:
    """Turnos que terminaron en error, separados por clase."""
    filas = [
        f"| {k} | {cid} | {clase} | `{causa}` |"
        for k, r in res.items()
        for clase, clave in (("infraestructura", "errores_infraestructura"),
                             ("sistema", "errores_sistema"))
        for cid, causa in r[clave].items()
    ]  # fmt: skip
    if not filas:
        return "## Errores de ejecución\n\nNinguno.\n"
    return (
        "## Errores de ejecución\n\n"
        "> **Infraestructura** (crédito, host caído, red): no es del sistema evaluado; se excluye "
        "de las tasas (`E` en la matriz). **Sistema** (modelo o integración): un usuario lo "
        "vería; cuenta como fallido (`✗e`).\n\n"
        "| Corrida | Caso | Clase | Causa |\n|---|---|---|---|\n" + "\n".join(filas) + "\n"
    )


def detalle_fallas(datos: dict[str, dict], clave: str) -> str:
    """Para cada caso que falla en `clave`: pregunta, ruta, respuesta y calificación."""
    out = [f"## Fallas de `{clave}`\n"]
    nube = {c["id"]: c for c in datos["cloud"]["casos"]}
    fb = datos[clave]["fallbacks"] or {}
    for c in datos[clave]["casos"]:
        if aprobado(c["conjunto"], c) is not False:  # aprobado, o error (va aparte)
            continue
        t = datos[clave]["trazas"].get(c["id"], {})
        n = nube.get(c["id"])
        out.append(
            f"### {c['id']} ({c['conjunto']}, {c['usuario']})\n\n"
            f"- Pregunta: {c['pregunta']}\n"
            f"- Nube: {_marca(n)}; "
            f"ruta local: `{c['ruta']}` → `{t.get('especialista')}`; "
            f"fallbacks del supervisor: {fb.get(c['id'], '?')}\n"
            f"- Llamadas: `{json.dumps(t.get('llamadas', []), ensure_ascii=False)[:600]}`\n"
            f"- Calificación: `{json.dumps(c.get('calificacion'), ensure_ascii=False)[:500]}`\n"
            f"- Respuesta: {(c.get('respuesta') or '(vacía)')[:500]!r}\n"
            + (f"- Error del sistema: `{c['_error_causa']}`\n" if c.get("error") else "")
        )
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Gráficas (estáticas, modo claro; paleta categórica de referencia validada,
# primeras tres ranuras + gris para la línea base "as shipped").
# --------------------------------------------------------------------------- #

COLOR = {
    "cloud": "#257de0",  # ranura 1
    "local": "#f47230",  # ranura 2
    "hybrid": "#00b894",  # ranura 3
    "naive": "#8a8a8a",  # énfasis: estado "antes", no una serie más
}
TEXTO, TEXTO_2, REJILLA = "#191919", "#666666", "#e6e6e6"


def _estilo(plt):
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.edgecolor": REJILLA,
            "axes.labelcolor": TEXTO_2,
            "xtick.color": TEXTO_2,
            "ytick.color": TEXTO,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "figure.dpi": 200,
        }
    )


def _nota_errores(fig, corridas: list[dict]) -> None:
    """Pie de figura si alguna corrida mostrada tuvo errores de ejecución excluidos."""
    n = sum(len(c["errores_infraestructura"]) for c in corridas)
    if n:
        fig.text(0.01, 0.005, f"Excludes {n} turn(s) lost to test-harness infrastructure "
                 "(API credit, host down); see casos.md.",
                 fontsize=7.5, color=TEXTO_2)  # fmt: skip


def graficas(res: dict[str, dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _estilo(plt)
    locales = [res[k] for k in ("local_r1", "local_r2") if k in res]
    naive = [res["local_naive"]] if "local_naive" in res else []
    hibrido = [res["hybrid"]] if "hybrid" in res else []

    # 1. Calidad por conjunto: gráfica de puntos (una fila por conjunto).
    series = [
        ("Cloud", COLOR["cloud"], [res["cloud"]], "o"),
        ("Hybrid", COLOR["hybrid"], hibrido, "D"),
        ("Local (fixed)", COLOR["local"], locales, "s"),
        ("Local (as shipped)", COLOR["naive"], naive, "o"),
    ]
    filas = list(CONJUNTOS)
    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    for i in range(len(filas)):
        ax.axhline(i, color=REJILLA, lw=0.8, zorder=0)
    desplaz = {"Cloud": -0.24, "Hybrid": -0.08, "Local (fixed)": 0.08, "Local (as shipped)": 0.24}
    for nombre, color, corridas, marca in series:
        if not corridas:
            continue
        for i, cj in enumerate(filas):
            vals = [c["por_conjunto"][cj] * 100 for c in corridas]
            y = i + desplaz[nombre]
            if len(vals) > 1:  # rango entre corridas repetidas
                ax.plot([min(vals), max(vals)], [y, y], color=color, lw=2, solid_capstyle="round")
            hueco = nombre == "Local (as shipped)"
            ax.scatter(
                statistics.mean(vals), y, s=46, marker=marca, zorder=3,
                facecolor="white" if hueco else color, edgecolor=color, linewidth=1.8,
                label=nombre if i == 0 else None,
            )  # fmt: skip
    ax.set_yticks(range(len(filas)), [NOMBRE_CONJUNTO[c] for c in filas])
    ax.invert_yaxis()
    ax.set_xlim(-2, 102)
    ax.set_xlabel("Cases passed (%)")
    ax.xaxis.grid(True, color=REJILLA, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    _nota_errores(fig, [c for _, _, cs, _ in series for c in cs])
    ax.legend(loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=4, frameon=False,
              fontsize=9, handletextpad=0.3, columnspacing=1.2)  # fmt: skip
    fig.tight_layout()
    fig.savefig(SALIDA / "fig_quality.png", facecolor="white")
    plt.close(fig)

    # 2. Latencia: p50 → p95 por perfil (un solo eje, segundos).
    perfiles = [
        ("Cloud", COLOR["cloud"], [res["cloud"]]),
        ("Hybrid", COLOR["hybrid"], hibrido),
        ("Local (fixed)", COLOR["local"], locales),
        ("Local (as shipped)", COLOR["naive"], naive),
    ]
    perfiles = [p for p in perfiles if p[2]]
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    for i, (_, color, cs) in enumerate(perfiles):
        p50 = statistics.mean(c["latencia_p50_s"] for c in cs)
        p95 = statistics.mean(c["latencia_p95_s"] for c in cs)
        ax.plot([p50, p95], [i, i], color=color, lw=2, solid_capstyle="round", zorder=2)
        ax.scatter([p50], [i], s=50, color=color, zorder=3)
        ax.scatter([p95], [i], s=50, facecolor="white", edgecolor=color, linewidth=1.8, zorder=3)
        ax.annotate(f"{p50:.1f} s", (p50, i), xytext=(0, 7), textcoords="offset points",
                    ha="center", fontsize=8.5, color=TEXTO)  # fmt: skip
        ax.annotate(f"{p95:.1f} s", (p95, i), xytext=(0, 7), textcoords="offset points",
                    ha="center", fontsize=8.5, color=TEXTO)  # fmt: skip
    ax.set_yticks(range(len(perfiles)), [p[0] for p in perfiles])
    ax.invert_yaxis()
    ax.set_ylim(len(perfiles) - 0.4, -0.7)
    ax.set_xlim(left=0)
    ax.set_xlabel("Seconds per turn  (filled dot: p50, hollow dot: p95)")
    ax.xaxis.grid(True, color=REJILLA, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    fig.tight_layout()
    fig.savefig(SALIDA / "fig_latency.png", facecolor="white")
    plt.close(fig)

    # 3. Costo contra calidad: cada perfil es un punto, etiquetado directo.
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    for nombre, color, cs in perfiles:
        x = statistics.mean(c["costo_por_consulta_usd"] for c in cs) * 1000
        y = statistics.mean(c["tasa_global"] for c in cs) * 100
        hueco = nombre == "Local (as shipped)"
        ax.scatter(x, y, s=70, facecolor="white" if hueco else color, edgecolor=color,
                   linewidth=1.8, zorder=3)  # fmt: skip
        ax.annotate(nombre, (x, y), xytext=(8, -3), textcoords="offset points",
                    fontsize=9, color=TEXTO)  # fmt: skip
    _nota_errores(fig, [c for _, _, cs in perfiles for c in cs])
    ax.set_xlabel("Model API cost per 1,000 turns (USD; local GPU electricity ≈ 0.06)")
    ax.set_ylabel("Cases passed (%)")
    ax.set_xlim(-1.5, max(c["costo_por_consulta_usd"] for c in res.values()) * 1000 * 1.35)
    ax.set_ylim(0, 100)
    ax.grid(True, color=REJILLA, lw=0.8)
    ax.spines["left"].set_visible(True)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(SALIDA / "fig_tradeoff.png", facecolor="white")
    plt.close(fig)


def main() -> None:
    datos = {k: d for k, _, et in CORRIDAS if (d := cargar(et)) is not None}
    res = {k: resumen_corrida(d) for k, d in datos.items()}
    (SALIDA / "resumen.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    partes = [
        "# Casos por corrida\n",
        "> Generado por `analisis.py`. Solo se listan casos que fallan en alguna corrida.\n",
        tabla_casos(datos),
        "",
        errores_ejecucion(res),
    ]
    for k in datos:
        if k != "cloud":
            partes.append(detalle_fallas(datos, k))
    (SALIDA / "casos.md").write_text("\n".join(partes))
    graficas(res)
    for k, r in res.items():
        if r["errores_infraestructura"]:
            print(
                f"AVISO: {k}: {len(r['errores_infraestructura'])} errores de infraestructura, "
                f"excluidos de las tasas: {', '.join(r['errores_infraestructura'])}"
            )
        if r["errores_sistema"]:
            print(
                f"AVISO: {k}: {len(r['errores_sistema'])} errores del sistema, contados como "
                f"fallidos: {', '.join(r['errores_sistema'])}"
            )
    for k, r in res.items():
        print(
            f"{k:16} pass {r['tasa_global']:.1%}  tabla {r['tabla_correcta']}  "
            f"ruta {r['ruta']:.2f}  "
            f"p50 {r['latencia_p50_s']:.1f}s p95 {r['latencia_p95_s']:.1f}s  "
            f"$/q {r['costo_por_consulta_usd']:.4f}  vacías {len(r['respuestas_vacias'])}  "
            f"fallbacks {r['fallbacks_supervisor']}"
        )


if __name__ == "__main__":
    main()
