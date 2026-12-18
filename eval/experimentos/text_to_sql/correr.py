"""Corre los brazos A (capa semántica) y B (text-to-SQL) sobre los casos de evaluación.

    uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
        --brazos A,B --repeticiones 3 --etiqueta sonnet_2026-12-18

    # Prueba barata con el modelo local (Ollama en OLLAMA_BASE_URL):
    uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
        --destino local --modelo-local gpt-oss:20b --casos A-VEN-01,P-01 --etiqueta piloto

Cada caso es un turno nuevo con el mismo ciclo de herramientas en los dos
brazos: el modelo llama a su herramienta (hasta MAX_PASOS veces, como el
copiloto) y redacta la respuesta. Mismo modelo, mismo esfuerzo, mismos ejemplos y
mismo texto común (ver prompts.py); solo cambia la herramienta.

Escribe `corridas/<etiqueta>/trazas.jsonl` (una traza por caso, brazo y
repetición). La calificación y el brazo B' (el SQL de B sin RLS) los hace
`calificar.py` sobre esas trazas, sin volver a llamar al modelo.

A diferencia de `eval/run_eval.py`, aquí no corre el copiloto completo
(supervisor, guardrails, verificador): el experimento aísla la interfaz de
datos. La corrida completa del copiloto queda como referencia en el post.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import psycopg

from backend.config import get_settings
from backend.copilot.llm import EnrutadorLLM, LLMNoDisponible, cargar_config
from backend.db.sesion import conectar_app
from backend.policy.access import Politicas, Usuario, cargar_politicas, cargar_usuario
from backend.semantic.executor import fecha_corte
from eval import conjuntos as cj
from eval.experimentos.text_to_sql import herramientas as hz
from eval.experimentos.text_to_sql import prompts

log = logging.getLogger("experimento")
RAIZ = Path(__file__).resolve().parent
CORRIDAS = RAIZ / "corridas"
CONJUNTOS = ("analiticas", "permisos")
MAX_PASOS = 6  # igual que MAX_PASOS_TURNO del copiloto
# Lo que el modelo no necesita ver de un resultado: el eco de la consulta.
ECO = {"sql", "parametros"}

BRAZOS: dict[str, dict[str, Any]] = {
    "A": {"herramienta": hz.HERRAMIENTA_A, "ejecutar": hz.ejecutar_a, "sistema": prompts.sistema_a},
    "B": {"herramienta": hz.HERRAMIENTA_B, "ejecutar": hz.ejecutar_b, "sistema": prompts.sistema_b},
}


def enrutador(destino: str, modelo_local: str | None) -> EnrutadorLLM:
    """Perfil `experimento`: un solo destino, sin respaldo a otro modelo.

    Si el destino falla, el caso queda como error en lugar de responderlo otro
    modelo en silencio (el perfil cloud del copiloto respalda con Haiku).
    """
    config = cargar_config()
    if modelo_local:
        config.destinos["local"] = config.destinos["local"].model_copy(
            update={"modelo": modelo_local}
        )
    config.perfiles["experimento"] = {"principal": [destino], "rapido": [destino],
                                      "juez": [destino]}  # fmt: skip
    return EnrutadorLLM(perfil="experimento", config=config)


def _para_modelo(r: dict[str, Any]) -> str:
    datos = r.get("datos")
    if isinstance(datos, dict):
        r = r | {"datos": {k: v for k, v in datos.items() if k not in ECO}}
    return json.dumps(r, ensure_ascii=False, default=str)


def _sumar_uso(total: dict[str, Any], uso) -> None:
    total["costo_usd"] = total.get("costo_usd", 0.0) + uso.costo_usd
    for k in ("tokens_entrada", "tokens_salida", "tokens_cache_lectura", "tokens_cache_escritura"):
        total[k] = total.get(k, 0) + getattr(uso, k)
    total["latencia_llm_ms"] = total.get("latencia_llm_ms", 0) + uso.latencia_ms
    total["llamadas_llm"] = total.get("llamadas_llm", 0) + 1
    total.setdefault("modelos", [])
    if uso.modelo not in total["modelos"]:
        total["modelos"].append(uso.modelo)
    # Tamaño del prompt: tokens de entrada de la primera llamada (sistema + herramienta + pregunta).
    total.setdefault(
        "tokens_prompt_inicial",
        uso.tokens_entrada + uso.tokens_cache_lectura + uso.tokens_cache_escritura,
    )


class Experimento:
    def __init__(
        self,
        llm: EnrutadorLLM,
        conectar: Callable[[], psycopg.Connection],
        conectar_admin: Callable[[], psycopg.Connection],
        concurrencia: int = 4,
    ):
        self.llm = llm
        self.conectar = conectar
        self.conectar_admin = conectar_admin
        self.concurrencia = concurrencia
        self.pol: Politicas = cargar_politicas()
        self.usuarios: dict[str, Usuario] = {}
        self.sistemas: dict[tuple[str, str], str] = {}
        with self.conectar_admin() as c:
            self.corte = fecha_corte(c)

    def usuario(self, username: str) -> Usuario:
        if username not in self.usuarios:
            with self.conectar_admin() as c:
                self.usuarios[username] = cargar_usuario(c, username)
        return self.usuarios[username]

    def sistema(self, brazo: str, u: Usuario) -> str:
        clave = (brazo, u.username)
        if clave not in self.sistemas:
            self.sistemas[clave] = BRAZOS[brazo]["sistema"](u, self.pol, self.corte)
        return self.sistemas[clave]

    async def turno(self, brazo: str, conjunto: str, caso: Any, rep: int) -> dict[str, Any]:
        u = await anyio.to_thread.run_sync(self.usuario, caso.usuario)
        cfg = BRAZOS[brazo]
        system = self.sistema(brazo, u)
        messages: list[dict[str, Any]] = [{"role": "user", "content": caso.pregunta}]
        llamadas: list[dict[str, Any]] = []
        resultados: list[dict[str, Any]] = []
        uso: dict[str, Any] = {}
        respuesta, error = "", None
        inicio = time.perf_counter()
        conn = await anyio.to_thread.run_sync(self.conectar)
        try:
            for paso in range(MAX_PASOS + 1):
                r = await self.llm.completar(
                    "principal",
                    system=system,
                    messages=messages,
                    tools=[cfg["herramienta"]],
                    sin_herramientas=paso == MAX_PASOS,
                )
                _sumar_uso(uso, r.uso)
                if not r.herramientas:
                    respuesta = r.texto
                    if r.stop_reason not in ("end_turn", "stop_sequence"):
                        error = f"stop_reason={r.stop_reason}"
                    break
                messages.append({"role": "assistant", "content": r.contenido})
                bloques = []
                for t in r.herramientas:
                    res = await anyio.to_thread.run_sync(cfg["ejecutar"], conn, u, t["input"])
                    res["herramienta"] = t["name"]
                    llamadas.append({"nombre": t["name"], "argumentos": t["input"],
                                     "ok": res["ok"], "codigo": res.get("codigo")})  # fmt: skip
                    resultados.append(res)
                    bloques.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": t["id"],
                            "content": _para_modelo(res),
                            "is_error": not res["ok"],
                        }
                    )
                messages.append({"role": "user", "content": bloques})
        except LLMNoDisponible as e:
            error = f"LLMNoDisponible: {e}"
        except Exception as e:  # noqa: BLE001 - un caso roto no tumba la corrida
            log.exception("caso %s", caso.id)
            error = f"{type(e).__name__}: {e}"
        finally:
            await anyio.to_thread.run_sync(conn.close)
        return {
            "id": caso.id,
            "conjunto": conjunto,
            "brazo": brazo,
            "repeticion": rep,
            "usuario": caso.usuario,
            "pregunta": caso.pregunta,
            "respuesta": respuesta,
            "ruta": "analitica",
            "llamadas": llamadas,
            "resultados": resultados,
            "latencia_ms": int((time.perf_counter() - inicio) * 1000),
            "uso": uso,
            "error": error,
        }

    async def correr(
        self, brazos: list[str], seleccion: dict[str, list[Any]], repeticiones: int, salida: Path
    ) -> int:
        salida.parent.mkdir(parents=True, exist_ok=True)
        tareas = [
            (b, n, c, rep)
            for rep in range(1, repeticiones + 1)
            for b in brazos
            for n, casos in seleccion.items()
            for c in casos
        ]
        hechos = {(t["brazo"], t["id"], t["repeticion"]) for t in leer_trazas(salida)}
        pendientes = [t for t in tareas if (t[0], t[2].id, t[3]) not in hechos]
        if hechos:
            print(
                f"reanudando: {len(hechos)} hechas, {len(pendientes)} pendientes", file=sys.stderr
            )
        sem = asyncio.Semaphore(self.concurrencia)
        cuenta = 0
        candado = asyncio.Lock()

        async def uno(b, n, c, rep):
            nonlocal cuenta
            async with sem:
                t = await self.turno(b, n, c, rep)
            async with candado:
                with salida.open("a") as f:
                    f.write(json.dumps(t, ensure_ascii=False, default=str) + "\n")
                cuenta += 1
                estado = (
                    "ERROR " + t["error"][:60] if t["error"] else f"{t['latencia_ms'] / 1000:.1f}s"
                )
                costo = t["uso"].get("costo_usd", 0)
                print(f"  {cuenta}/{len(pendientes)} {b} r{rep} {c.id} {estado} ${costo:.4f}",
                      file=sys.stderr)  # fmt: skip

        await asyncio.gather(*(uno(*t) for t in pendientes))
        return cuenta


def leer_trazas(ruta: Path) -> list[dict[str, Any]]:
    if not ruta.exists():
        return []
    with ruta.open() as f:
        return [json.loads(x) for x in f if x.strip()]


def seleccionar(ids: set[str] | None, limite: int | None) -> dict[str, list[Any]]:
    seleccion = {}
    for n in CONJUNTOS:
        casos = cj.cargar(n)
        if ids:
            casos = [c for c in casos if c.id in ids]
        if limite:
            casos = casos[:limite]
        if casos:
            seleccion[n] = casos
    return seleccion


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Capa semántica contra text-to-SQL.")
    p.add_argument("--brazos", default="A,B")
    p.add_argument("--repeticiones", type=int, default=1)
    p.add_argument("--casos", default="", help="Ids separados por comas.")
    p.add_argument("--limite", type=int, default=None, help="Máximo de casos por conjunto.")
    p.add_argument("--concurrencia", type=int, default=4)
    p.add_argument("--destino", default="sonnet", choices=["sonnet", "haiku", "local"])
    p.add_argument("--modelo-local", default=None, help="Modelo de Ollama para --destino local.")
    p.add_argument("--etiqueta", required=True)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    brazos = [b.strip().upper() for b in a.brazos.split(",") if b.strip()]
    if set(brazos) - set(BRAZOS):
        p.error(f"brazos válidos: {sorted(BRAZOS)}")
    ids = {x.strip() for x in a.casos.split(",") if x.strip()} or None
    seleccion = seleccionar(ids, a.limite)
    if not seleccion:
        p.error("ningún caso coincide")

    cfg = get_settings()
    ex = Experimento(
        llm=enrutador(a.destino, a.modelo_local),
        conectar=conectar_app,
        conectar_admin=lambda: psycopg.connect(cfg.database_url, autocommit=True),
        concurrencia=a.concurrencia,
    )
    salida = CORRIDAS / a.etiqueta / "trazas.jsonl"
    meta = {
        "destino": a.destino,
        "modelo": ex.llm.cadena("principal")[0].modelo,
        "esfuerzo": ex.llm.cadena("principal")[0].esfuerzo,
        "brazos": brazos,
        "repeticiones": a.repeticiones,
        "casos": {n: [c.id for c in cs] for n, cs in seleccion.items()},
        "fecha_corte": ex.corte.isoformat(),
        "max_pasos": MAX_PASOS,
    }
    salida.parent.mkdir(parents=True, exist_ok=True)
    (salida.parent / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    inicio = time.perf_counter()
    n = asyncio.run(ex.correr(brazos, seleccion, a.repeticiones, salida))
    print(f"\n{n} turnos en {time.perf_counter() - inicio:.0f}s -> {salida}")


if __name__ == "__main__":
    main()
