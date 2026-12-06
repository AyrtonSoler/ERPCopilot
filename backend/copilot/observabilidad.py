"""Trazas de cada turno en Langfuse (opcional).

Se activa solo si `LANGFUSE_PUBLIC_KEY` y `LANGFUSE_SECRET_KEY` están definidas
(el servidor se levanta con `docker compose --profile observability up -d`). Sin
llaves, todo aquí es un no-op y el sistema funciona igual: la bitácora de
auditoría ya guarda costo, latencia y decisión de cada turno
(backend/copilot/operacion.py), así que la evaluación y el TCO no dependen de
Langfuse.

Cada turno se exporta **al terminar**, a partir del estado final del grafo, como
una traza con:

- raíz `turno` (tipo agent): mensaje, respuesta, decisión, latencia, ruta;
- una `generation` por llamada al modelo, con modelo, tokens y costo en USD
  calculado con la tabla de config/models.yaml;
- un `tool` por herramienta con argumentos y resultado (ok o código), nunca
  los datos que devolvió (pueden ser confidenciales o pesados);
- un `guardrail` por regla que actuó y un `evaluator` con el veredicto del
  verificador.

Atributos de la traza: usuario (username de demo), sesión (id de la
conversación), etiquetas (rol, decisión) y `version` = hash de
backend/copilot/prompts.py, para comparar versiones de prompt en Langfuse.

Como la exportación es posterior, los tiempos de cada observación no reflejan
la cascada real del turno; la latencia real va en `metadata` (turno y cada
llamada al modelo).
"""

from __future__ import annotations

import hashlib
import logging
from functools import cache
from pathlib import Path
from typing import Any

from backend.config import get_settings
from backend.copilot import prompts
from backend.policy.access import Usuario

log = logging.getLogger(__name__)

# Cambia cada vez que cambia el texto de los prompts: así Langfuse agrupa trazas
# por versión de prompt sin un registro aparte.
VERSION_PROMPTS = hashlib.sha256(Path(prompts.__file__).read_bytes()).hexdigest()[:10]


@cache
def cliente() -> Any | None:
    """Cliente de Langfuse, o None si no hay llaves (observabilidad apagada)."""
    s = get_settings()
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse

        return Langfuse(
            public_key=s.langfuse_public_key,
            secret_key=s.langfuse_secret_key,
            host=s.langfuse_host or "http://localhost:3000",
            environment=s.entorno,
        )
    except Exception:  # noqa: BLE001 - la observabilidad nunca tumba la app
        log.exception("no se pudo crear el cliente de Langfuse; trazas desactivadas")
        return None


def _uso_generacion(u: dict[str, Any]) -> dict[str, int]:
    return {
        "input": int(u.get("tokens_entrada", 0)),
        "output": int(u.get("tokens_salida", 0)),
        "cache_read_input_tokens": int(u.get("tokens_cache_lectura", 0)),
        "cache_creation_input_tokens": int(u.get("tokens_cache_escritura", 0)),
    }


def exportar_turno(
    usuario: Usuario,
    mensaje: str,
    conversacion_id: str,
    final: dict[str, Any],
    respuesta: str,
    latencia_ms: int,
    decision: str,
    error: str | None,
    lf: Any | None = None,
) -> str | None:
    """Envía el turno a Langfuse. Devuelve el id de traza (None si está apagado).

    El SDK encola y envía en segundo plano; un fallo solo se registra en el log.
    """
    lf = lf if lf is not None else cliente()
    if lf is None:
        return None
    try:
        from langfuse import propagate_attributes

        # La raíz es la observación *actual*: así los atributos de traza
        # (usuario, sesión, etiquetas, versión) se propagan a todo el turno.
        with (
            lf.start_as_current_observation(
                name="turno",
                as_type="agent",
                input=mensaje,
                metadata={
                    "rol": usuario.rol,
                    "pregunta": final.get("pregunta"),
                    "especialista": final.get("especialista"),
                    "pasos": final.get("pasos", 0),
                    "latencia_ms": latencia_ms,
                    "datos_sinteticos": True,
                },
            ) as raiz,
            propagate_attributes(
                user_id=usuario.username,
                session_id=conversacion_id,
                tags=[usuario.rol, decision],
                trace_name="turno",
                version=VERSION_PROMPTS,
            ),
        ):
            for u in final.get("usos", []):
                raiz.start_observation(
                    name=f"llm:{u.get('destino', '?')}",
                    as_type="generation",
                    model=u.get("modelo"),
                    usage_details=_uso_generacion(u),
                    cost_details={"total": float(u.get("costo_usd", 0.0))},
                    metadata={"latencia_ms": u.get("latencia_ms")},
                ).end()
            for ll in final.get("llamadas", []):
                raiz.start_observation(
                    name=ll["nombre"],
                    as_type="tool",
                    input=ll.get("argumentos"),
                    output={"ok": ll.get("ok"), "codigo": ll.get("codigo")},
                    level="DEFAULT" if ll.get("ok") else "WARNING",
                ).end()
            for h in final.get("guardrails", []):
                raiz.start_observation(
                    name=f"guardrail:{h.get('regla')}",
                    as_type="guardrail",
                    input={"etapa": h.get("etapa"), "detalle": h.get("detalle")},
                    output=h.get("accion"),
                    level="WARNING" if h.get("accion") == "bloqueo" else "DEFAULT",
                ).end()
            if final.get("verificacion"):
                v = final["verificacion"]
                raiz.start_observation(
                    name="verificador",
                    as_type="evaluator",
                    output=v,
                    level="WARNING" if v.get("cifras_sin_respaldo") else "DEFAULT",
                ).end()
            raiz.update(
                output=respuesta,
                level="ERROR" if error else "DEFAULT",
                status_message=error or decision,
            )
            return raiz.trace_id
    except Exception:  # noqa: BLE001 - la observabilidad nunca tumba la respuesta
        log.exception("no se pudo exportar el turno %s a Langfuse", conversacion_id)
        return None


def vaciar() -> None:
    """Envía lo pendiente (CLI y evaluación, que terminan pronto)."""
    lf = cliente()
    if lf is not None:
        try:
            lf.flush()
        except Exception:  # noqa: BLE001
            log.exception("no se pudo vaciar la cola de Langfuse")
