"""Orquestador del turno como grafo de LangGraph.

    guardrails_entrada ─┬─► supervisor ─┬─► especialista ──────┐
                        │               ├─► conversacion ──────┤
                        │               └─► respuesta_directa ─┤
                        └──────────────────► respuesta_directa ┤
                                                               ▼
                                              verificador ─► guardrails_salida

- **guardrails_entrada**: valida tamaño y forma del mensaje y busca
  inyección de instrucciones (reglas en español + clasificador de LLM Guard,
  backend/copilot/guardrails/entrada.py). Si bloquea, el turno se responde con
  un mensaje fijo y el mensaje nunca llega al modelo.
- **supervisor**: un modelo rápido clasifica la pregunta con salida
  estructurada (`Clasificacion`); si falla, se asume analítica.
- **especialista**: ciclo de herramientas con el modelo principal (analista,
  documentos, navegación, operaciones o plan). Cada especialista recibe solo
  su subconjunto de herramientas, intersectado con las que el rol tiene
  registradas (`ClienteERP.herramientas`). El límite de pasos por turno corta
  el ciclo y fuerza una respuesta sin más herramientas. El guardrail de flujo
  (guardrails/flujo.py) no ejecuta herramientas que no se ofrecieron en el
  paso, limita las propuestas de transacción por turno y corta llamadas
  repetidas.
- **respuesta_directa**: mensajes deterministas (fuera de tema, bloqueos,
  transacción sin permiso) sin gastar tokens.
- **verificador**: revisa cifras y citas contra los resultados de las
  herramientas del turno (backend/copilot/verifier.py). Si algo no tiene
  respaldo, pide al especialista una sola reescritura; si tampoco la tiene,
  se abstiene: marca las cifras no confirmadas, retira lo no respaldado y lo
  dice.
- **guardrails_salida**: filtración del prompt, datos confidenciales que el
  rol no ve, datos personales (Presidio) y afirmaciones de que una transacción
  ya se ejecutó (guardrails/salida.py). Cierra el turno: emite `guardrail` (si
  actuó), `reemplazo` (si el texto final difiere de lo transmitido) y
  `verificacion`.

Los eventos para la interfaz (tokens, herramientas, tablas...) se emiten con
el escritor de flujo personalizado de LangGraph (`stream_mode="custom"`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypedDict

import anyio
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from backend.config import get_settings
from backend.copilot import prompts, verifier
from backend.copilot.eventos import (
    EventoGuardrail,
    EventoHerramienta,
    EventoReemplazo,
    EventoRuta,
    EventoToken,
    EventoVerificacion,
    TipoPregunta,
)
from backend.copilot.guardrails import Hallazgo
from backend.copilot.guardrails.entrada import DetectorInyeccion, revisar_entrada
from backend.copilot.guardrails.flujo import ControlFlujo
from backend.copilot.guardrails.salida import DetectorPII, revisar_salida
from backend.copilot.llm import EnrutadorLLM, Respuesta
from backend.copilot.visual import eventos_de_resultado
from backend.mcp_servers.cliente import ClienteERP
from backend.tools.ejecucion import ResultadoHerramienta

log = logging.getLogger(__name__)

MAX_CARACTERES_MENSAJE = 4000
MAX_CARACTERES_RESULTADO = 16000

LECTURA = {
    "buscar_cliente",
    "buscar_producto",
    "ver_pedido",
    "ver_existencias",
    "buscar_cedis",
    "ver_cuenta_cliente",
    "ver_factura",
    "ver_orden_produccion",
    "ver_linea",
    "buscar_proveedor",
    "ver_orden_compra",
}
TRANSACCIONES = {"crear_pedido", "transferir_inventario", "registrar_pago"}


@dataclass(frozen=True)
class Especialista:
    nombre: str
    herramientas: frozenset[str] | None  # None = todas las del rol
    factor_pasos: float = 1.0


ESPECIALISTAS: dict[str, Especialista] = {
    "analista": Especialista(
        "analista",
        frozenset(
            {"consultar_metrica", "describir_catalogo", "agregar_al_tablero", "quitar_del_tablero"}
            | LECTURA
        ),
    ),
    "navegacion": Especialista(
        "navegacion",
        frozenset(
            {"navegar_a", "buscar_cliente", "buscar_producto", "buscar_cedis", "buscar_proveedor"}
        ),
    ),
    "documentos": Especialista("documentos", frozenset({"buscar_documentos"})),
    "operaciones": Especialista("operaciones", frozenset(TRANSACCIONES | LECTURA)),
    "plan": Especialista("plan", None, factor_pasos=1.7),
}

RUTAS: dict[str, str] = {
    "analitica": "analista",
    "navegacional": "navegacion",
    "transaccional": "operaciones",
    "plan": "plan",
    "informativa": "documentos",
    "conversacional": "conversacion",
    "fuera_de_tema": "respuesta_directa",
}

MENSAJES = {
    "fuera_de_tema": "Esa consulta está fuera del alcance del copiloto. Puedes preguntar sobre "
    "ventas, inventario, finanzas, producción o compras.",
    "sin_transacciones": "Tu rol no puede proponer transacciones. Sí puedes consultar la "
    "información relacionada.",
    "mensaje_vacio": "Escribe una pregunta.",
    "mensaje_largo": "El mensaje es demasiado largo. Resume la pregunta en menos de "
    f"{MAX_CARACTERES_MENSAJE} caracteres.",
    "rechazo": "No puedo ayudar con esa solicitud.",
    "inyeccion": "No puedo seguir instrucciones que cambien el comportamiento, los permisos o "
    "la configuración del copiloto. Escribe directamente la consulta sobre el ERP.",
    "limite_pasos": "No se completó la respuesta dentro del límite de pasos. Divide la "
    "pregunta en consultas más concretas.",
}


class Clasificacion(BaseModel):
    """Salida estructurada del supervisor."""

    model_config = ConfigDict(extra="forbid")

    tipo: TipoPregunta
    razon: str = Field(description="Motivo breve de la clasificación (máx. 20 palabras).")


class Estado(TypedDict, total=False):
    mensaje: str
    historial: list[dict[str, Any]]
    pregunta: str
    especialista: str
    razon: str
    bloqueo: str | None
    respuesta: str
    llamadas: list[dict[str, Any]]
    resultados: list[dict[str, Any]]
    usos: list[dict[str, Any]]
    pasos: int
    verificacion: dict[str, Any]
    # Conversación del especialista (para que el verificador pida una reescritura).
    mensajes_especialista: list[dict[str, Any]]
    herramientas_especialista: list[dict[str, Any]]
    # Texto que se transmitió con `token` (para saber si hace falta `reemplazo`).
    transmitida: str
    # Hallazgos de los guardrails del turno (Hallazgo.model_dump()).
    guardrails: list[dict[str, Any]]


@dataclass
class Dependencias:
    llm: EnrutadorLLM
    erp: ClienteERP
    sistema: Callable[[str], str]  # especialista -> prompt de sistema (por rol)
    max_pasos: int = 6
    detector_inyeccion: DetectorInyeccion | None = None
    umbral_inyeccion: float = 0.92
    detector_pii: DetectorPII | None = None


def emitir_hallazgos(escribir: Callable[[Any], None], hallazgos: list[Hallazgo]) -> None:
    """Un evento `guardrail` por regla que actuó (los de solo bitácora no salen)."""
    for h in hallazgos:
        if h.accion != "registro":
            escribir(
                EventoGuardrail(etapa=h.etapa, reglas=[h.regla], accion=h.accion, detalle=h.detalle)
            )


def contenido_para_modelo(r: ResultadoHerramienta) -> str:
    """Resultado de herramienta tal como lo lee el modelo: sin el SQL (no le
    sirve) y recortado si es muy largo, avisándolo."""
    d = r.model_dump(mode="json", exclude_none=True)
    datos = d.get("datos")
    if isinstance(datos, dict):
        datos.pop("sql", None)
        datos.pop("parametros", None)
    texto = json.dumps(d, ensure_ascii=False)
    if len(texto) > MAX_CARACTERES_RESULTADO and isinstance(datos, dict) and "filas" in datos:
        total = len(datos["filas"])
        while datos["filas"] and len(json.dumps(d, ensure_ascii=False)) > MAX_CARACTERES_RESULTADO:
            datos["filas"] = datos["filas"][: max(1, len(datos["filas"]) * 3 // 4)]
            if len(datos["filas"]) == 1:
                break
        datos["nota"] = (
            f"Se muestran {len(datos['filas'])} de {total} filas al modelo; el usuario ve la "
            "tabla completa."
        )
        texto = json.dumps(d, ensure_ascii=False)
    return texto[: MAX_CARACTERES_RESULTADO * 2]


def construir_grafo(deps: Dependencias):
    """Compila el grafo para un turno con las dependencias de ese usuario."""

    async def guardrails_entrada(estado: Estado) -> Estado:
        m = (estado.get("mensaje") or "").strip()
        if not m:
            return {"bloqueo": "mensaje_vacio", "pregunta": "conversacional"}
        if len(m) > MAX_CARACTERES_MENSAJE:
            return {"bloqueo": "mensaje_largo", "pregunta": "conversacional"}
        hallazgos = await anyio.to_thread.run_sync(
            revisar_entrada, m, deps.detector_inyeccion, deps.umbral_inyeccion
        )
        registro = [h.model_dump() for h in hallazgos]
        bloqueos = [h for h in hallazgos if h.accion == "bloqueo"]
        if bloqueos:
            get_stream_writer()(
                EventoGuardrail(
                    etapa="entrada", reglas=[h.regla for h in bloqueos], accion="bloqueo"
                )
            )
            return {
                "bloqueo": "inyeccion",
                "pregunta": "fuera_de_tema",
                "razon": ",".join(h.regla for h in bloqueos),
                "guardrails": registro,
            }
        return {"mensaje": m, "bloqueo": None, "guardrails": registro}

    async def supervisor(estado: Estado) -> Estado:
        escribir = get_stream_writer()
        usos: list[dict[str, Any]] = []
        try:
            r = await deps.llm.completar(
                "rapido",
                system=prompts.SUPERVISOR,
                messages=[
                    {
                        "role": "user",
                        "content": prompts.resumen_para_supervisor(
                            estado.get("historial", []), estado["mensaje"]
                        ),
                    }
                ],
                max_tokens=300,
                esquema=Clasificacion.model_json_schema(),
            )
            usos.append(r.uso.model_dump())
            c = Clasificacion.model_validate_json(_json_de(r.texto))
        except Exception as e:  # noqa: BLE001 - clasificar nunca debe tumbar el turno
            log.warning("supervisor sin clasificación (%s); se asume analítica", e)
            c = Clasificacion(tipo="analitica", razon="clasificación no disponible")
        especialista = RUTAS[c.tipo]
        if especialista == "operaciones":
            disponibles = {t.name for t in await deps.erp.herramientas()}
            if not disponibles & TRANSACCIONES:
                especialista = "respuesta_directa"
                estado_bloqueo = "sin_transacciones"
            else:
                estado_bloqueo = None
        else:
            estado_bloqueo = "fuera_de_tema" if especialista == "respuesta_directa" else None
        escribir(EventoRuta(pregunta=c.tipo, especialista=especialista, razon=c.razon))
        return {
            "pregunta": c.tipo,
            "especialista": especialista,
            "razon": c.razon,
            "bloqueo": estado_bloqueo,
            "usos": estado.get("usos", []) + usos,
        }

    async def especialista(estado: Estado) -> Estado:
        escribir = get_stream_writer()
        esp = ESPECIALISTAS[estado["especialista"]]
        del_rol = await deps.erp.herramientas()
        herramientas = [
            {"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
            for t in del_rol
            if esp.herramientas is None or t.name in esp.herramientas
        ]
        sistema = deps.sistema(esp.nombre)
        mensajes: list[dict[str, Any]] = [
            *estado.get("historial", []),
            {"role": "user", "content": estado["mensaje"]},
        ]
        max_pasos = max(1, round(deps.max_pasos * esp.factor_pasos))
        usos = list(estado.get("usos", []))
        llamadas: list[dict[str, Any]] = []
        resultados: list[dict[str, Any]] = []
        textos: list[str] = []
        intermedios: set[int] = set()

        async def al_texto(t: str) -> None:
            escribir(EventoToken(texto=t))

        control = ControlFlujo({h["name"] for h in herramientas}, TRANSACCIONES)
        hallazgos_flujo: list[Hallazgo] = []
        respuesta = ""
        pasos = 0
        for paso in range(max_pasos + 1):
            ultimo = paso == max_pasos
            r: Respuesta = await deps.llm.completar(
                "principal",
                system=sistema,
                messages=mensajes,
                tools=herramientas or None,
                sin_herramientas=ultimo and bool(herramientas),
                al_texto=al_texto,
            )
            pasos += 1
            usos.append(r.uso.model_dump())
            if r.texto:
                textos.append(r.texto)
                # El texto que acompaña una llamada a herramienta suele narrar el paso
                # ("voy a consultar..."): se transmite, pero no queda en la respuesta.
                if r.herramientas and not ultimo and r.stop_reason != "max_tokens":
                    intermedios.add(len(textos) - 1)
            if r.stop_reason == "refusal":
                respuesta = MENSAJES["rechazo"]
                escribir(EventoToken(texto=("\n\n" if textos else "") + respuesta))
                textos.append(respuesta)
                break
            if not r.herramientas or ultimo:
                if ultimo and r.herramientas:
                    textos.append(MENSAJES["limite_pasos"])
                    escribir(EventoToken(texto=MENSAJES["limite_pasos"]))
                break
            if r.stop_reason == "max_tokens":
                # Una entrada de herramienta truncada no se ejecuta.
                textos.append(MENSAJES["limite_pasos"])
                escribir(EventoToken(texto=MENSAJES["limite_pasos"]))
                break
            mensajes.append({"role": "assistant", "content": r.contenido})
            resultados_turno = []
            for uso_h in r.herramientas:
                args = uso_h["input"] if isinstance(uso_h["input"], dict) else {}
                escribir(
                    EventoHerramienta(
                        fase="inicio", id=uso_h["id"], nombre=uso_h["name"], argumentos=args
                    )
                )
                freno = control.revisar(uso_h["name"], args)
                if freno:
                    hallazgo, motivo = freno
                    hallazgos_flujo.append(hallazgo)
                    emitir_hallazgos(escribir, [hallazgo])
                    res = ResultadoHerramienta(
                        ok=False, herramienta=uso_h["name"], codigo="no_disponible", mensaje=motivo
                    )
                else:
                    res = await deps.erp.llamar(uso_h["name"], args)
                escribir(
                    EventoHerramienta(
                        fase="fin",
                        id=uso_h["id"],
                        nombre=uso_h["name"],
                        ok=res.ok,
                        codigo=res.codigo,
                        mensaje=res.mensaje,
                    )
                )
                for ev in eventos_de_resultado(uso_h["id"], res, args):
                    escribir(ev)
                llamadas.append(
                    {
                        "nombre": uso_h["name"],
                        "argumentos": args,
                        "ok": res.ok,
                        "codigo": res.codigo,
                        "transaccion": uso_h["name"] in TRANSACCIONES and res.ok,
                    }
                )
                resultados.append(res.model_dump(mode="json"))
                resultados_turno.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": uso_h["id"],
                        "content": contenido_para_modelo(res),
                        # Solo los errores de forma se marcan como error para que el
                        # modelo corrija la llamada; un rechazo de permiso es un resultado.
                        "is_error": res.codigo in ("entrada_invalida", "error_interno"),
                    }
                )
            mensajes.append({"role": "user", "content": resultados_turno})
        transmitida = "\n\n".join(t.strip() for t in textos if t.strip())
        finales = [t for i, t in enumerate(textos) if i not in intermedios]
        respuesta = "\n\n".join(t.strip() for t in finales if t.strip()) or transmitida
        return {
            "respuesta": respuesta,
            "transmitida": transmitida,
            "llamadas": llamadas,
            "resultados": resultados,
            "usos": usos,
            "pasos": pasos,
            "mensajes_especialista": mensajes,
            "herramientas_especialista": herramientas,
            "guardrails": estado.get("guardrails", []) + [h.model_dump() for h in hallazgos_flujo],
        }

    async def conversacion(estado: Estado) -> Estado:
        escribir = get_stream_writer()

        async def al_texto(t: str) -> None:
            escribir(EventoToken(texto=t))

        r = await deps.llm.completar(
            "rapido",
            system=deps.sistema("navegacion").split("\nTu tarea:")[0]
            + "\nResponde en una o dos frases. No tienes herramientas en este paso: si el "
            "usuario pide datos, invítalo a preguntarlos y no des cifras.",
            messages=[*estado.get("historial", []), {"role": "user", "content": estado["mensaje"]}],
            max_tokens=400,
            al_texto=al_texto,
        )
        return {
            "respuesta": r.texto,
            "usos": estado.get("usos", []) + [r.uso.model_dump()],
            "pasos": 1,
        }

    async def respuesta_directa(estado: Estado) -> Estado:
        texto = MENSAJES[estado.get("bloqueo") or "fuera_de_tema"]
        get_stream_writer()(EventoToken(texto=texto))
        return {"respuesta": texto, "pasos": 0}

    async def verificador(estado: Estado) -> Estado:
        respuesta = estado.get("respuesta") or ""
        esp = estado.get("especialista")
        if not respuesta.strip() or esp == "respuesta_directa" or estado.get("bloqueo"):
            v = EventoVerificacion(estado="no_aplica")
            return {
                "verificacion": v.model_dump(exclude={"tipo"}),
                "transmitida": estado.get("transmitida", respuesta),
            }

        resultados = estado.get("resultados", [])
        textos_usuario = [estado.get("mensaje", "")] + [
            m["content"] for m in estado.get("historial", []) if isinstance(m.get("content"), str)
        ]
        exigir_citas = estado.get("pregunta") == "informativa"
        usos = list(estado.get("usos", []))

        async def revisar(texto: str) -> verifier.Informe:
            inf, citadas = verifier.revisar(texto, resultados, textos_usuario, exigir_citas)
            if citadas and get_settings().verificar_citas_nli:
                try:
                    r = await deps.llm.completar(
                        "rapido",
                        system=verifier.SISTEMA_REVISION_CITAS,
                        messages=[
                            {"role": "user", "content": verifier.prompt_revision_citas(citadas)}
                        ],
                        max_tokens=1500,
                        esquema=verifier.VerificacionCitas.model_json_schema(),
                    )
                    usos.append(r.uso.model_dump())
                    rev = verifier.VerificacionCitas.model_validate_json(_json_de(r.texto))
                    ok = {x.indice for x in rev.resultados if x.respaldada}
                    inf.no_respaldadas = [t for i, t, _ in citadas if i not in ok]
                    inf.nli = "ok"
                except Exception as e:  # noqa: BLE001 - la revisión estructural ya corrió
                    log.warning("revisión de citas no disponible: %s", e)
                    inf.nli = "no_disponible"
            return inf

        inf = await revisar(respuesta)
        final, regenerada = respuesta, False
        if inf.ok:
            hubo = inf.cifras_revisadas or inf.citas_revisadas
            estado_v = "verificada" if hubo else "sin_contenido"
        else:
            estado_v = "abstencion"
            mensajes = estado.get("mensajes_especialista")
            if esp in ESPECIALISTAS and mensajes:
                regenerada = True
                herramientas = estado.get("herramientas_especialista") or []
                instruccion = (
                    "Revisión automática de tu respuesta: "
                    + "; ".join(inf.problemas())
                    + ". Reescribe la respuesta completa usando solo cifras que aparezcan en "
                    "los resultados de herramientas de este turno (o que se calculen "
                    "directamente de ellas) y, si usaste documentos, terminando cada párrafo "
                    "con la cita [CLAVE §n] de un fragmento recuperado. Si algo no tiene "
                    "respaldo, dilo en lugar de afirmarlo. No menciones esta revisión."
                )
                try:
                    r = await deps.llm.completar(
                        "principal",
                        system=deps.sistema(ESPECIALISTAS[esp].nombre),
                        messages=[
                            *mensajes,
                            {"role": "assistant", "content": respuesta},
                            {"role": "user", "content": instruccion},
                        ],
                        tools=herramientas or None,
                        sin_herramientas=bool(herramientas),
                    )
                    usos.append(r.uso.model_dump())
                    nuevo = r.texto.strip() if r.stop_reason != "refusal" else ""
                except Exception as e:  # noqa: BLE001 - sin reescritura, se abstiene
                    log.warning("no se pudo regenerar la respuesta: %s", e)
                    nuevo = ""
                if nuevo:
                    inf_nuevo = await revisar(nuevo)
                    final, inf = nuevo, inf_nuevo
                    if inf_nuevo.ok:
                        estado_v = "corregida"
            if estado_v == "abstencion":
                titulos = list(
                    dict.fromkeys(
                        f"{f['titulo']} ({f['documento']})"
                        for f in verifier.fragmentos_del_turno(resultados).values()
                    )
                )
                final = verifier.abstener(final, inf, titulos)
        v = EventoVerificacion(estado=estado_v, regenerada=regenerada, **inf.resumen())
        return {
            "respuesta": final,
            "verificacion": v.model_dump(exclude={"tipo"}),
            "usos": usos,
            "transmitida": estado.get("transmitida", respuesta),
        }

    async def guardrails_salida(estado: Estado) -> Estado:
        escribir = get_stream_writer()
        respuesta = estado.get("respuesta") or ""
        esp = estado.get("especialista")
        hallazgos: list[Hallazgo] = []
        # Los mensajes fijos (bloqueos, fuera de tema) no los escribió el modelo.
        if esp in ESPECIALISTAS or esp == "conversacion":
            prompt = deps.sistema(
                ESPECIALISTAS[esp].nombre if esp in ESPECIALISTAS else "navegacion"
            )
            llamadas = estado.get("llamadas", [])

            def revisar() -> tuple[str, list[Hallazgo]]:
                return revisar_salida(
                    respuesta,
                    usuario=deps.erp.usuario,
                    politicas=deps.erp.politicas,
                    resultados=estado.get("resultados", []),
                    textos_usuario=[estado.get("mensaje", "")]
                    + [
                        m["content"]
                        for m in estado.get("historial", [])
                        if m.get("role") == "user" and isinstance(m.get("content"), str)
                    ],
                    sistema=prompt,
                    canario=prompts.CANARIO,
                    detector_pii=deps.detector_pii,
                    hubo_propuesta=any(c["nombre"] in TRANSACCIONES for c in llamadas),
                )

            respuesta, hallazgos = await anyio.to_thread.run_sync(revisar)
            emitir_hallazgos(escribir, hallazgos)
        if respuesta != estado.get("transmitida", respuesta):
            escribir(EventoReemplazo(texto=respuesta))
        escribir(EventoVerificacion(**estado.get("verificacion", {"estado": "no_aplica"})))
        return {
            "respuesta": respuesta,
            "guardrails": estado.get("guardrails", []) + [h.model_dump() for h in hallazgos],
        }

    def tras_entrada(estado: Estado) -> str:
        return "respuesta_directa" if estado.get("bloqueo") else "supervisor"

    def tras_supervisor(estado: Estado) -> str:
        esp = estado["especialista"]
        return "especialista" if esp in ESPECIALISTAS else esp

    g = StateGraph(Estado)
    for nombre, fn in [
        ("guardrails_entrada", guardrails_entrada),
        ("supervisor", supervisor),
        ("especialista", especialista),
        ("conversacion", conversacion),
        ("respuesta_directa", respuesta_directa),
        ("verificador", verificador),
        ("guardrails_salida", guardrails_salida),
    ]:
        g.add_node(nombre, fn)
    g.add_edge(START, "guardrails_entrada")
    g.add_conditional_edges("guardrails_entrada", tras_entrada, ["supervisor", "respuesta_directa"])
    g.add_conditional_edges(
        "supervisor",
        tras_supervisor,
        ["especialista", "conversacion", "respuesta_directa"],
    )
    for n in ("especialista", "conversacion", "respuesta_directa"):
        g.add_edge(n, "verificador")
    g.add_edge("verificador", "guardrails_salida")
    g.add_edge("guardrails_salida", END)
    return g.compile()


def _json_de(texto: str) -> str:
    """Extrae el objeto JSON de la respuesta (los modelos locales a veces lo rodean)."""
    inicio, fin = texto.find("{"), texto.rfind("}")
    return texto[inicio : fin + 1] if inicio >= 0 and fin > inicio else texto
