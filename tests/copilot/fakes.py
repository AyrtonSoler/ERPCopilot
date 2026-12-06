"""LLM guionado para probar el orquestador sin llamar a ningún modelo."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from backend.copilot.llm import Respuesta, Uso

Paso = dict[str, Any] | Callable[[list[dict[str, Any]]], dict[str, Any]]


class LLMGuionado:
    """Imita a `EnrutadorLLM.completar`.

    - `clasificacion`: lo que responde el supervisor (uso "rapido" con esquema).
    - `guion`: lista de pasos del modelo principal. Cada paso es
      {"texto": str} o {"herramientas": [(nombre, args), ...]} (con "texto" opcional, que
      va antes de la llamada), o una función
      que recibe los mensajes y devuelve uno de esos. La reescritura que pide
      el verificador también consume un paso.
    - `citas_no_respaldadas`: índices que la revisión de citas (esquema
      `VerificacionCitas`) marca como no sostenidos; por omisión, ninguno.
    """

    def __init__(
        self,
        clasificacion: str = "analitica",
        guion: list[Paso] | None = None,
        citas_no_respaldadas: set[int] | None = None,
    ):
        self.clasificacion = clasificacion
        self.guion = list(guion or [])
        self.citas_no_respaldadas = citas_no_respaldadas or set()
        self.llamadas: list[dict[str, Any]] = []

    async def completar(
        self,
        uso,
        *,
        system,
        messages,
        tools=None,
        al_texto=None,
        esquema=None,
        sin_herramientas=False,
        **_,
    ):
        self.llamadas.append(
            {
                "uso": uso,
                "system": system,
                "messages": list(messages),
                "tools": tools,
                "sin_herramientas": sin_herramientas,
                "esquema": (esquema or {}).get("title"),
            }
        )
        u = Uso(
            destino="falso",
            modelo="claude-sonnet-5-5",
            tokens_entrada=100,
            tokens_salida=20,
            costo_usd=0.0004,
        )
        if esquema is not None and esquema.get("title") == "VerificacionCitas":
            afirmaciones = json.loads(messages[-1]["content"])["afirmaciones"]
            texto = json.dumps(
                {
                    "resultados": [
                        {
                            "indice": a["indice"],
                            "respaldada": a["indice"] not in self.citas_no_respaldadas,
                            "motivo": "guion",
                        }
                        for a in afirmaciones
                    ]
                }
            )
            return Respuesta([{"type": "text", "text": texto}], [], "end_turn", u)
        if esquema is not None:
            texto = json.dumps({"tipo": self.clasificacion, "razon": "guion"})
            return Respuesta([{"type": "text", "text": texto}], [], "end_turn", u)
        if uso == "rapido" or not self.guion:
            texto = "Hola, ¿en qué te ayudo?"
            if al_texto:
                await al_texto(texto)
            return Respuesta([{"type": "text", "text": texto}], [], "end_turn", u)
        paso = self.guion.pop(0)
        if callable(paso):
            paso = paso(messages)
        if "herramientas" in paso and not sin_herramientas:
            bloques = [
                {"type": "tool_use", "id": f"tu_{len(self.llamadas)}_{i}", "name": n, "input": a}
                for i, (n, a) in enumerate(paso["herramientas"])
            ]
            # Un paso puede traer texto antes de la llamada ("voy a consultar...").
            previo = [{"type": "text", "text": paso["texto"]}] if paso.get("texto") else []
            if previo and al_texto:
                await al_texto(paso["texto"])
            return Respuesta(previo + bloques, bloques, "tool_use", u)
        texto = paso.get("texto", "Listo.")
        if al_texto:
            await al_texto(texto)
        return Respuesta(
            [{"type": "text", "text": texto}], [{"type": "text", "text": texto}], "end_turn", u
        )
