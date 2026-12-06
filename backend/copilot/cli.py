"""Chat del copiloto en la terminal, sin front (`make chat`).

    uv run python -m backend.copilot.cli --usuario cfo
    uv run python -m backend.copilot.cli --usuario vendedor -m "¿cómo va mi cartera?"

Usa el mismo orquestador, servidor MCP y permisos que la API. Las tarjetas de
transacción se resuelven con comandos, igual que con el clic en el front:

    /pendientes            transacciones por aprobar
    /aprobar <id>          revalida y ejecuta (acepta el prefijo del id)
    /rechazar <id> [motivo]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import psycopg

from backend.copilot import observabilidad
from backend.copilot.eventos import UsoTurno
from backend.copilot.orquestador import Copiloto
from backend.db.sesion import conectar_app
from backend.policy.access import PermisoDenegado, cargar_politicas, cargar_usuario
from backend.tools import aprobacion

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
            print(f"\n{VERDE}[tarjeta {ev.id[:8]}] {ev.resumen} ({estado}){FIN}{AZUL}")
            for v in ev.validaciones:
                marca = "✓" if v["ok"] else "✗"
                print(f"{GRIS}    {marca} {v['detalle']}{FIN}{AZUL}")
            if ev.ejecutable:
                print(f"{GRIS}    /aprobar {ev.id[:8]}  ·  /rechazar {ev.id[:8]}{FIN}{AZUL}")
        elif t == "guardrail":
            reglas = ", ".join(ev.reglas)
            print(f"\n{ROJO}[guardrail {ev.etapa}: {ev.accion} · {reglas}]{FIN}{AZUL}")
        elif t == "reemplazo":
            print(
                f"\n{GRIS}[respuesta final, tras verificación y guardrails]{FIN}\n{AZUL}{ev.texto}"
            )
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


def resolver_comando(usuario, linea: str) -> None:
    """/pendientes, /aprobar <id>, /rechazar <id> [motivo] — los mismos pasos que la API."""
    partes = linea.split(maxsplit=2)
    cmd, prefijo = partes[0], (partes[1] if len(partes) > 1 else "")
    with conectar_app() as conn:
        pendientes = aprobacion.listar(conn, usuario, "pendiente")
        if cmd == "/pendientes":
            for t in pendientes:
                vence = t.expira_en.astimezone()
                print(f"{VERDE}{t.id[:8]}{FIN} {t.resumen} (vence {vence:%H:%M})")
            if not pendientes:
                print(f"{GRIS}No tienes transacciones pendientes.{FIN}")
            return
        ids = [t.id for t in pendientes if t.id.startswith(prefijo)] if prefijo else []
        if len(ids) != 1:
            print(f"{ROJO}Indica el id de una transacción pendiente (/pendientes).{FIN}")
            return
        try:
            if cmd == "/aprobar":
                t = aprobacion.aprobar(conn, usuario, cargar_politicas(), ids[0])
            else:
                t = aprobacion.rechazar(
                    conn, usuario, ids[0], partes[2] if len(partes) > 2 else None
                )
        except (aprobacion.TransaccionNoEncontrada, aprobacion.TransaccionYaResuelta) as e:
            print(f"{ROJO}{e}{FIN}")
            return
        except PermisoDenegado as e:
            print(f"{ROJO}{e.mensaje}{FIN}")
            return
    color = VERDE if t.estatus == "aprobada" else ROJO
    print(f"{color}[{t.estatus}] {t.mensaje}{FIN}")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Chat con Vera, la asistente de Acerta, en la terminal."
    )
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
        f"{GRIS}Acerta · Vera (datos sintéticos) · {usuario.nombre} · {rol}. "
        f"/pendientes, /aprobar <id>, /rechazar <id>. Ctrl-D para salir.{FIN}"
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
            if mensaje.strip().split(" ")[0] in ("/pendientes", "/aprobar", "/rechazar"):
                resolver_comando(usuario, mensaje.strip())
            elif mensaje.strip():
                conv = await preguntar(cp, usuario, mensaje, conv)

    try:
        asyncio.run(correr())
    finally:
        observabilidad.vaciar()  # trazas pendientes de Langfuse, si está activo


if __name__ == "__main__":
    main()
