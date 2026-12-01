"""Chat del copiloto en la terminal, sin front (`make chat`).

    uv run python -m backend.copilot.cli --usuario cfo
    uv run python -m backend.copilot.cli --usuario vendedor -m "¿cómo va mi cartera?"

Usa el mismo orquestador, servidor MCP y permisos que la API.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import psycopg

from backend.copilot.eventos import UsoTurno
from backend.copilot.orquestador import Copiloto
from backend.db.sesion import conectar_app
from backend.policy.access import cargar_politicas, cargar_usuario

GRIS, AZUL, VERDE, ROJO, FIN = "\033[90m", "\033[94m", "\033[92m", "\033[91m", "\033[0m"


def _tabla(ev) -> str:
    cols = [c.nombre for c in ev.columnas]
    filas = [[str(f.get(c, "")) for c in cols] for f in ev.filas[:15]]
    anchos = [
        max(len(c), *(len(f[i]) for f in filas)) if filas else len(c) for i, c in enumerate(cols)
    ]
    lineas = ["  ".join(c.ljust(a) for c, a in zip(cols, anchos, strict=True))]
    lineas += ["  ".join(v.ljust(a) for v, a in zip(f, anchos, strict=True)) for f in filas]
    if len(ev.filas) > 15:
        lineas.append(f"… {len(ev.filas) - 15} filas más")
    return "\n".join(lineas)


async def preguntar(cp: Copiloto, usuario, mensaje: str, conv: str | None) -> str | None:
    """Imprime los eventos del turno conforme llegan; regresa el id de conversación."""
    print(AZUL, end="")
    async for ev in cp.turno(usuario, mensaje, conv):
        t = ev.tipo
        if t == "token":
            print(ev.texto, end="", flush=True)
        elif t == "ruta":
            print(f"{GRIS}[{ev.pregunta} → {ev.especialista}]{FIN}{AZUL}")
        elif t == "herramienta" and ev.fase == "inicio":
            args = json.dumps(ev.argumentos, ensure_ascii=False)[:160]
            print(f"{GRIS}  · {ev.nombre} {args}{FIN}{AZUL}")
        elif t == "herramienta" and not ev.ok:
            print(f"{GRIS}    ↳ {ev.codigo}: {ev.mensaje}{FIN}{AZUL}")
        elif t == "tabla":
            print(f"\n{VERDE}{ev.titulo} — {ev.periodo}\n{_tabla(ev)}{FIN}{AZUL}")
        elif t == "enlace":
            print(f"\n{VERDE}→ {ev.titulo}: {ev.ruta}{FIN}{AZUL}")
        elif t == "transaccion":
            estado = "lista para aprobar" if ev.ejecutable else "con validaciones fallidas"
            print(f"\n{VERDE}[tarjeta] {ev.resumen} ({estado}){FIN}{AZUL}")
        elif t == "reemplazo":
            print(f"\n{GRIS}[el verificador reemplazó la respuesta]{FIN}\n{AZUL}{ev.texto}")
        elif t == "verificacion":
            detalle = f"{ev.cifras_revisadas} cifras, {ev.citas_revisadas} citas"
            if ev.cifras_sin_respaldo:
                detalle += f"; sin respaldo: {', '.join(ev.cifras_sin_respaldo)}"
            print(f"\n{GRIS}[verificación: {ev.estado} · {detalle}]{FIN}{AZUL}", end="")
        elif t == "error":
            print(f"\n{ROJO}{ev.mensaje}{FIN}{AZUL}")
        elif t == "fin":
            u: UsoTurno = ev.uso
            print(
                f"\n{GRIS}[{ev.latencia_ms} ms · {u.llamadas_llm} llamadas · "
                f"{u.tokens_entrada}+{u.tokens_salida} tokens · ${u.costo_usd:.4f} USD · "
                f"{', '.join(u.modelos) or '—'}]{FIN}"
            )
            conv = ev.conversacion_id
    return conv


def main() -> None:
    ap = argparse.ArgumentParser(description="Chat del Copiloto ERP en la terminal.")
    ap.add_argument("--usuario", default="cfo", help="username de demo (p. ej. vendedor)")
    ap.add_argument("-m", "--mensaje", help="una sola pregunta y salir")
    a = ap.parse_args()
    try:
        with conectar_app() as conn, conn.transaction():
            usuario = cargar_usuario(conn, a.usuario)
    except (LookupError, psycopg.OperationalError) as e:
        sys.exit(f"No pude cargar al usuario {a.usuario!r}: {e}")
    rol = cargar_politicas().rol(usuario).nombre
    print(
        f"{GRIS}Copiloto ERP (datos sintéticos) · {usuario.nombre} · {rol}. Ctrl-D para salir.{FIN}"
    )
    cp = Copiloto()

    async def correr() -> None:
        conv = None
        if a.mensaje:
            await preguntar(cp, usuario, a.mensaje, conv)
            return
        while True:
            try:
                mensaje = input("\n› ")
            except EOFError:
                print()
                return
            if mensaje.strip():
                conv = await preguntar(cp, usuario, mensaje, conv)

    asyncio.run(correr())


if __name__ == "__main__":
    main()
