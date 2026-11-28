"""Crea el esquema `erp` y lo llena con los datos sintéticos.

Uso:
    uv run python -m data.generator.seed [--semilla 42] [--sin-validar]

Es idempotente: cada corrida borra y recrea el esquema `erp` con la misma
semilla, por lo que el resultado es siempre el mismo.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import psycopg

from backend.config import get_settings
from data.generator.generate import GenConfig, Tabla, generar

DB_DIR = Path(__file__).resolve().parents[2] / "backend" / "db"
SCHEMA_SQL = DB_DIR / "schema.sql"
RLS_SQL = DB_DIR / "rls.sql"

# Orden de carga que respeta las llaves foráneas.
ORDEN_CARGA = (
    "metadatos",
    "plantas",
    "cedis",
    "lineas_producto",
    "lineas_produccion",
    "productos",
    "usuarios",
    "clientes",
    "contactos",
    "pedidos",
    "pedido_lineas",
    "facturas",
    "pagos",
    "presupuesto",
    "inventario_movimientos",
    "ordenes_produccion",
    "paros",
    "proveedores",
    "ordenes_compra",
)
# Columnas jsonb: se serializan antes del COPY.
COLUMNAS_JSON = {("metadatos", "valor"), ("usuarios", "alcance")}


def _preparar(nombre: str, tabla: Tabla) -> list[tuple]:
    idx_json = [i for i, c in enumerate(tabla.columnas) if (nombre, c) in COLUMNAS_JSON]
    if not idx_json:
        return tabla.filas
    out = []
    for fila in tabla.filas:
        fila = list(fila)
        for i in idx_json:
            fila[i] = json.dumps(fila[i], ensure_ascii=False)
        out.append(tuple(fila))
    return out


def cargar(conn: psycopg.Connection, tablas: dict[str, Tabla]) -> dict[str, int]:
    """Aplica el esquema, carga las tablas con COPY y activa RLS. Devuelve conteos."""
    conteos = {}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        for nombre in ORDEN_CARGA:
            tabla = tablas[nombre]
            columnas = ", ".join(tabla.columnas)
            with cur.copy(f"COPY erp.{nombre} ({columnas}) FROM STDIN") as copy:
                for fila in _preparar(nombre, tabla):
                    copy.write_row(fila)
            conteos[nombre] = len(tabla.filas)
            # Ajusta la secuencia de identidad para que las altas nuevas no choquen.
            if "id" in tabla.columnas:
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('erp.{nombre}', 'id'), "
                    f"(SELECT coalesce(max(id), 1) FROM erp.{nombre}))"
                )
        # Rol de la aplicación y seguridad a nivel de fila (segunda defensa).
        cur.execute(RLS_SQL.read_text(encoding="utf-8"))
        cur.execute("ANALYZE")
    conn.commit()
    return conteos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semilla", type=int, default=get_settings().seed)
    parser.add_argument("--sin-validar", action="store_true", help="omite las validaciones")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    tablas = generar(GenConfig(semilla=args.semilla))
    t1 = time.perf_counter()
    with psycopg.connect(get_settings().database_url) as conn:
        conteos = cargar(conn, tablas)
        t2 = time.perf_counter()
        print(f"Datos sintéticos generados en {t1 - t0:.1f} s y cargados en {t2 - t1:.1f} s:")
        for nombre, n in conteos.items():
            print(f"  {nombre:<24}{n:>8}")
        if args.sin_validar:
            return 0
        from data.generator.validate import imprimir, validar

        resultados = validar(conn)
        imprimir(resultados)
        return 0 if all(r.ok for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
