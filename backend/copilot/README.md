# Copiloto: capa LLM y orquestador

```
mensaje ─▶ guardrails_entrada ─▶ supervisor ─▶ analista | navegacion | operaciones | plan
                 │                    │              conversacion | documentos | respuesta_directa
                 └──▶ respuesta_directa ◀──┘                        │
                                              verificador ─▶ guardrails_salida ─▶ fin
```

| Archivo | Qué hace |
| --- | --- |
| `llm.py` | Enrutador de modelos: perfiles, cadena de respaldo, circuit breaker, costo |
| `graph.py` | Grafo LangGraph: clasificación, especialistas con bucle de herramientas, límite de pasos |
| `prompts.py` | Prompts de sistema por especialista y ejemplos de `ConsultaEstructurada` |
| `orquestador.py` | Un turno: sesión MCP con identidad firmada, streaming de eventos, historial, auditoría |
| `eventos.py` | Contrato de eventos con el front (ver `docs/api.md`) |
| `visual.py` | Tablas, gráficas ECharts, enlaces y tarjetas armadas en código desde los resultados |
| `audit.py` | Registro del turno en `erp.auditoria` (campos M8.3) |
| `cli.py` | `make chat USUARIO=vendedor` |

## Supervisor y especialistas

El supervisor usa el modelo rápido con salida estructurada (JSON Schema) y clasifica en
`informativa`, `analitica`, `navegacional`, `transaccional`, `plan`, `conversacional` o
`fuera_de_tema`. Si la clasificación falla, la pregunta va al analista.

Cada especialista recibe **solo** su subconjunto de herramientas, intersectado con las que
el rol tiene registradas en el servidor MCP: lo que el rol no puede usar ni siquiera
aparece en el esquema que ve el modelo. Una pregunta transaccional de un rol sin permisos
de transacción se contesta sin invocar al modelo principal. `fuera_de_tema` y un mensaje
vacío o de más de 4000 caracteres se contestan con un mensaje fijo.

**Límite de pasos.** El bucle modelo → herramienta tiene un tope (`MAX_PASOS_TURNO`, 6;
×1.7 para `plan`). En la última vuelta se llama al modelo con `tool_choice: none` para que
redacte con lo que ya tiene. Las respuestas cortadas (`max_tokens`) o rechazadas
(`refusal`) nunca ejecutan herramientas.

## Robustez de la capa LLM

Tres niveles, de adentro hacia afuera:

1. **Reintentos del SDK** (`max_reintentos` por destino): backoff exponencial con jitter
   ante errores de conexión, 408, 409, 429 y 5xx, respetando `retry-after`. Cada destino
   tiene su `timeout_s`.
2. **Circuit breaker propio por destino** (`Circuito` en `llm.py`, configurado en
   `config/models.yaml`):
   - *cerrado*: las llamadas pasan; cada fallo transitorio, ya agotados los reintentos, se anota;
   - *abierto*: con `umbral_fallos` fallos dentro de `ventana_s`, el destino se salta sin
     llamarlo durante `enfriamiento_s`;
   - *medio abierto*: pasado el enfriamiento se deja pasar **una** llamada de prueba; si
     responde, el circuito se cierra y, si falla, vuelve a abrirse.

   Los errores de la petición (400, 401, 403, 404, 422) no cuentan como fallo del proveedor
   ni activan el respaldo: son errores nuestros y se reportan.
3. **Cadena de destinos por perfil** (`LLM_PROFILE`): si un destino falla o tiene el
   circuito abierto se pasa al siguiente (`cloud`: Sonnet 5.5 → Haiku 5.5; `hybrid`:
   Sonnet 5.5 → modelo local). Solo se cambia de modelo si todavía no se transmitió texto
   al usuario; si el flujo se corta a media respuesta, el turno termina con un error claro
   para no mezclar dos respuestas.

Además, Sonnet 5.5 usa `fallbacks: "default"`: si los clasificadores de seguridad de la
API declinan una petición, la API la reintenta del lado del servidor con el modelo que
Anthropic recomienda para esa categoría.

Un destino sin credenciales (no hay `ANTHROPIC_API_KEY`) se salta sin abrir su circuito y,
si ninguno tiene, el usuario recibe un mensaje que explica cómo configurarlas.

## Costo

Cada llamada devuelve un `Uso` con tokens de entrada, salida y caché, y su costo calculado
con la tabla `precios` de `config/models.yaml` (USD por millón de tokens). El turno suma
los usos, los manda en el evento `fin` y los guarda en `erp.auditoria.detalle`. El prompt
de sistema (reglas, accesos del rol y catálogo semántico) se cachea con
`cache_control: ephemeral`.

## Por qué el SDK de Anthropic y no LiteLLM

El plan mencionaba LiteLLM Router. Se usó el SDK oficial porque da acceso directo a
salida estructurada, `effort`, caché de prompt, streaming ansioso de herramientas y
respaldo por rechazo del servidor, y porque Ollama y vLLM exponen la API de Messages:
el mismo cliente sirve para el perfil local apuntando `base_url` al servidor de la GPU.
El enrutamiento, los reintentos y el circuit breaker que habría dado LiteLLM viven en
`llm.py`, son explícitos y tienen pruebas (`tests/copilot/test_llm.py`).
