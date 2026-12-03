"""Reporte de operación a partir de la bitácora de auditoría.

    uv run python -m backend.copilot.operacion --dias 7      # o: make operacion DIAS=7

Es el monitoreo que no depende de Langfuse: cada turno ya guarda en
`erp.auditoria.detalle` tokens, costo, modelos, latencia, decisión, verificación
y hallazgos de guardrails (backend/copilot/audit.py). Este módulo agrega esos
datos por periodo y por rol en un reporte Markdown con:

- volumen, costo total y costo por turno (insumo del TCO);
- latencia p50/p95 por rol;
- turnos bloqueados, con error o con cifras sin respaldo (señales de calidad);
- reglas de guardrails que más actuaron (señales de abuso);
- transacciones propuestas, aprobadas, rechazadas y expiradas (supervisión humana).

Se conecta con `DATABASE_URL` (el rol de la aplicación no puede leer la
bitácora, por diseño).
"""

from __future__ import annotations

import argparse
from typing import Any

import psycopg

from backend.config import get_settings

# Turnos del periodo (una fila por turno) con lo que se agrega.
TURNOS = """
SELECT a.rol,
       a.decision,
       (a.detalle ->> 'latencia_ms')::numeric AS latencia_ms,
       coalesce((a.detalle -> 'uso' ->> 'costo_usd')::numeric, 0) AS costo,
       coalesce((a.detalle -> 'uso' ->> 'tokens_entrada')::int, 0) AS tokens_entrada,
       coalesce((a.detalle -> 'uso' ->> 'tokens_salida')::int, 0) AS tokens_salida,
       jsonb_array_length(coalesce(a.detalle -> 'verificacion' -> 'cifras_sin_respaldo',
                                   '[]'::jsonb)) AS sin_respaldo,
       a.detalle -> 'verificacion' ->> 'estado' AS verificacion
  FROM erp.auditoria a
 WHERE a.tipo_evento = 'turno' AND a.ts >= now() - make_interval(days => %(dias)s)
"""

POR_ROL = f"""
WITH t AS ({TURNOS})
SELECT rol,
       count(*) AS turnos,
       sum(costo) AS costo,
       avg(costo) AS costo_turno,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY latencia_ms) AS p50,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latencia_ms) AS p95,
       count(*) FILTER (WHERE decision NOT IN ('respondida', 'error')) AS bloqueados,
       count(*) FILTER (WHERE decision = 'error') AS errores,
       count(*) FILTER (WHERE sin_respaldo > 0) AS con_cifras_sin_respaldo
  FROM t GROUP BY ROLLUP (rol) ORDER BY rol NULLS LAST
"""

DECISIONES = f"WITH t AS ({TURNOS}) SELECT decision, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"

GUARDRAILS = """
SELECT g ->> 'etapa' AS etapa, g ->> 'regla' AS regla, g ->> 'accion' AS accion, count(*)
  FROM erp.auditoria a, jsonb_array_elements(coalesce(a.detalle -> 'guardrails', '[]')) g
 WHERE a.tipo_evento = 'turno' AND a.ts >= now() - make_interval(days => %(dias)s)
 GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT 15
"""

MODELOS = """
SELECT m AS modelo, count(*)
  FROM erp.auditoria a, jsonb_array_elements_text(coalesce(a.detalle -> 'uso' -> 'modelos', '[]')) m
 WHERE a.tipo_evento = 'turno' AND a.ts >= now() - make_interval(days => %(dias)s)
 GROUP BY 1 ORDER BY 2 DESC
"""

TRANSACCIONES = """
SELECT tipo, estatus, count(*)
  FROM erp.transacciones_pendientes
 WHERE creada_en >= now() - make_interval(days => %(dias)s)
 GROUP BY 1, 2 ORDER BY 1, 2
"""


def resumen(conn: psycopg.Connection, dias: int = 7) -> dict[str, Any]:
    p = {"dias": dias}
    return {
        "dias": dias,
        "por_rol": [
            dict(
                zip(
                    [
                        "rol",
                        "turnos",
                        "costo",
                        "costo_turno",
                        "p50",
                        "p95",
                        "bloqueados",
                        "errores",
                        "con_cifras_sin_respaldo",
                    ],
                    f,
                    strict=True,
                )
            )  # fmt: skip
            for f in conn.execute(POR_ROL, p).fetchall()
        ],
        "decisiones": conn.execute(DECISIONES, p).fetchall(),
        "guardrails": conn.execute(GUARDRAILS, p).fetchall(),
        "modelos": conn.execute(MODELOS, p).fetchall(),
        "transacciones": conn.execute(TRANSACCIONES, p).fetchall(),
    }


def _n(x: Any, dec: int = 0) -> str:
    return "—" if x is None else f"{float(x):,.{dec}f}"


def markdown(r: dict[str, Any]) -> str:
    lineas = [
        f"# Operación del copiloto — últimos {r['dias']} días",
        "",
        "> Fuente: `erp.auditoria` (un registro por turno). Datos sintéticos.",
        "",
        "## Volumen, costo y latencia por rol",
        "",
        "| Rol | Turnos | Costo USD | USD/turno | p50 s | p95 s | Bloqueados | Errores "
        "| Con cifras sin respaldo |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for f in r["por_rol"]:
        rol = f["rol"] or "**Total**"
        lineas.append(
            f"| {rol} | {f['turnos']} | {_n(f['costo'], 4)} | {_n(f['costo_turno'], 4)} | "
            f"{_n(f['p50'] and f['p50'] / 1000, 1)} | {_n(f['p95'] and f['p95'] / 1000, 1)} | "
            f"{f['bloqueados']} | {f['errores']} | {f['con_cifras_sin_respaldo']} |"
        )
    secciones = [
        ("Decisiones", ["Decisión", "Turnos"], r["decisiones"]),
        ("Guardrails que actuaron", ["Etapa", "Regla", "Acción", "Veces"], r["guardrails"]),
        ("Modelos que respondieron", ["Modelo", "Turnos"], r["modelos"]),
        ("Transacciones propuestas", ["Tipo", "Estatus", "Cantidad"], r["transacciones"]),
    ]
    for titulo, cab, filas in secciones:
        lineas += ["", f"## {titulo}", ""]
        if not filas:
            lineas.append("Sin registros en el periodo.")
            continue
        lineas += ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
        lineas += ["| " + " | ".join(str(x) for x in f) + " |" for f in filas]
    return "\n".join(lineas) + "\n"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Reporte de operación desde la bitácora.")
    p.add_argument("--dias", type=int, default=7)
    a = p.parse_args(argv)
    with psycopg.connect(get_settings().database_url) as conn:
        print(markdown(resumen(conn, a.dias)))


if __name__ == "__main__":
    main()
