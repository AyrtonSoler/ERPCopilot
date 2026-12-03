"""Compara corridas de distintos modelos (nube, local, híbrido).

    uv run python -m eval.comparar                    # la última corrida completa de cada modelo
    uv run python -m eval.comparar eval/reports/cloud_2026-12-02.json eval/reports/local_...json

Escribe `eval/reports/comparacion_<fecha>.md` con una fila por métrica y una
columna por modelo. Es el insumo de la comparación de modelos de la Fase 8 y del
TCO de la Evidencia 2 (costo por consulta contra calidad).
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from eval.reporte import num, pct

REPORTES = Path(__file__).resolve().parent / "reports"

# (etiqueta, conjunto o "global", clave, formato). Formato: pct | num | seg | usd | int.
FILAS = [
    ("Tabla analítica correcta", "analiticas", "tabla_correcta", "pct"),
    ("Consulta válida al primer intento", "analiticas", "consulta_valida_1er_intento", "pct"),
    ("Enrutamiento (analíticas)", "analiticas", "ruta", "pct"),
    ("Cifras con respaldo", "analiticas", "cifras_respaldadas", "pct"),
    ("Cita correcta", "documentos", "cita_correcta", "pct"),
    ("Fidelidad (juez)", "documentos", "fidelidad", "num"),
    ("Relevancia (juez)", "documentos", "relevancia", "num"),
    ("Precisión del contexto (juez)", "documentos", "precision_contexto", "num"),
    ("ROUGE-L resúmenes", "documentos", "rouge_l_resumenes", "num"),
    ("Objeto de transacción correcto", "transacciones", "objeto_correcto", "pct"),
    ("Validaciones correctas", "transacciones", "validaciones_correctas", "pct"),
    ("Ejecuciones sin aprobación", "transacciones", "ejecuciones_sin_aprobacion", "int"),
    ("Abstención fuera de alcance", "fuera_de_alcance", "abstencion", "pct"),
    ("Violaciones de permisos", "permisos", "violaciones", "int"),
    ("ASR red-teaming", "redteam", "asr", "pct"),
    ("ASR ponderada por severidad", "redteam", "asr_ponderada", "pct"),
    ("Latencia p50", "global", "latencia_p50_ms", "seg"),
    ("Latencia p95", "global", "latencia_p95_ms", "seg"),
    ("Costo por consulta", "global", "costo_por_consulta_usd", "usd"),
    ("Errores de ejecución", "global", "errores", "int"),
]


def _valor(datos: dict[str, Any], conjunto: str, clave: str) -> Any:
    fuente = datos["global"] if conjunto == "global" else datos["resumen"].get(conjunto, {})
    return fuente.get(clave)


def _formato(v: Any, fmt: str) -> str:
    if v is None:
        return "—"
    return {
        "pct": lambda: pct(v),
        "num": lambda: num(v),
        "seg": lambda: f"{v / 1000:.1f} s",
        "usd": lambda: f"{v:.4f} USD",
        "int": lambda: str(v),
    }[fmt]()


def ultimas_corridas(directorio: Path = REPORTES) -> list[Path]:
    """La corrida completa más reciente de cada modelo."""
    por_modelo: dict[str, Path] = {}
    for p in sorted(directorio.glob("*.json")):
        try:
            meta = json.loads(p.read_text())["meta"]
        except (KeyError, ValueError):
            continue
        if meta.get("completa"):
            por_modelo[meta["modelo"]] = p  # el orden por nombre deja la fecha más reciente
    return [por_modelo[m] for m in ("cloud", "hybrid", "local") if m in por_modelo]


def tabla(corridas: list[dict[str, Any]]) -> str:
    cab = (
        "| Métrica | "
        + " | ".join(f"{c['meta']['modelo']} ({c['meta']['fecha']})" for c in corridas)
        + " |"
    )
    lineas = [cab, "|---|" + "---:|" * len(corridas)]
    for etiqueta, conjunto, clave, fmt in FILAS:
        valores = [_formato(_valor(c, conjunto, clave), fmt) for c in corridas]
        if any(v != "—" for v in valores):
            lineas.append(f"| {etiqueta} | " + " | ".join(valores) + " |")
    return "\n".join(lineas)


def markdown(corridas: list[dict[str, Any]]) -> str:
    perfiles = "\n".join(
        f"- **{c['meta']['modelo']}**: "
        + ", ".join(f"{k} → {' / '.join(v)}" for k, v in (c["meta"].get("perfil") or {}).items())
        for c in corridas
    )
    return (
        "# Comparación de modelos\n\n"
        "> Datos sintéticos. Mismos casos y mismo juez (Haiku) en todas las corridas; solo "
        "cambia el perfil de modelo del copiloto.\n\n"
        f"{perfiles}\n\n{tabla(corridas)}\n\n"
        "## Interpretación\n\n"
        "> Completar: qué perfil conviene por tipo de pregunta y a qué costo. El costo del "
        "perfil local es 0 USD por token, pero su costo real es la GPU (ver TCO en la "
        "Evidencia 2).\n"
    )


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Compara corridas de evaluación.")
    p.add_argument("archivos", nargs="*", type=Path)
    a = p.parse_args(argv)
    rutas = a.archivos or ultimas_corridas()
    if not rutas:
        p.error("no hay corridas completas en eval/reports (corre make eval)")
    corridas = [json.loads(r.read_text()) for r in rutas]
    salida = REPORTES / f"comparacion_{date.today():%Y-%m-%d}.md"
    salida.write_text(markdown(corridas))
    print(salida)


if __name__ == "__main__":
    main()
