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
| `verifier.py` | Verificador de cifras y citas: extracción, respaldo con tolerancia, abstención |
| `guardrails/` | Entrada (inyección), flujo (llamadas por turno) y salida (PII, confidencial, prompt) |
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

## Verificador

Cada respuesta pasa por `verificador` antes de cerrarse el turno:

1. **Cifras.** Se extraen los números de la respuesta en formato mexicano ("3,645.1 t",
   "$73.6 millones", "35 mil", "15.3 %", "-29.1 %"). No cuentan fechas, años sueltos,
   folios, claves, SKU, fracciones de pulgada ni los enteros 0, 1 y 2. Cada cifra debe
   coincidir, con tolerancia de media unidad en el último dígito escrito, con un valor de
   los resultados de herramientas del turno o con un derivado directo de ellos: diferencias,
   variaciones y participaciones porcentuales entre valores de la misma métrica (o de la
   misma fila), sumas, promedios y conteos. Las cifras que escribió el usuario también
   cuentan.
2. **Citas.** Cada `[CLAVE §n]` debe ser un fragmento que `buscar_documentos` devolvió en
   el turno. En preguntas informativas, cada párrafo con contenido lleva cita.
3. **Respaldo de lo citado.** El modelo rápido, con salida estructurada, revisa si cada
   párrafo citado está sostenido por sus fragmentos (verificación post-generación tipo
   NLI). Si esa llamada falla, se registra `revision_citas: no_disponible` y quedan las
   revisiones 1 y 2.

Si algo falla, se pide al especialista **una** reescritura (sin herramientas, con la lista
de problemas). Si la reescritura tampoco tiene respaldo, el copiloto **se abstiene**: marca
cada cifra no confirmada como `[cifra no confirmada]`, retira los párrafos sin respaldo
documental y dice qué no pudo confirmar. Las tablas y gráficas no pasan por aquí: salen
directo de la base.

El resultado va en el evento `verificacion`, en `fin.verificacion` y en la auditoría del
turno.

**Límites conocidos.** El verificador comprueba que una cifra *exista* en los datos del
turno, no que se use en el contexto correcto: "vendimos 40,132.4 t" pasaría aunque esa
cifra fuera producción. El chequeo NLI de citas mitiga esto en documentos; en cifras lo
mitigan los prompts y la evaluación de la Fase 8.

## Transacciones: aprobación

El modelo solo **propone** (`crear_pedido`, `registrar_pago`, `transferir_inventario`):
la herramienta resuelve entidades en el alcance, valida y guarda la propuesta. No existe
herramienta para aprobar. La ejecución la dispara el usuario con
`POST /transacciones/{id}/aprobar` (o `/aprobar <id>` en `make chat`) y la hace
`backend/tools/aprobacion.py`, en una sola transacción de base de datos:

1. bloquea la propuesta (`FOR UPDATE`): dos clics no la ejecutan dos veces;
2. exige que sea del usuario (RLS además oculta las ajenas), que siga pendiente y que no
   haya vencido (30 min);
3. comprueba que el rol **todavía** tenga permiso de transacción en el área;
4. **revalida** las mismas reglas de la propuesta con los datos del momento, con candados
   sobre cliente, factura o existencia (otro pedido pudo consumir el crédito);
5. escribe con la identidad del usuario: RLS impide, por ejemplo, que un vendedor dé de
   alta un pedido de un cliente ajeno. El folio del pedido sale de una función de la base
   (`erp.siguiente_folio_pedido`), porque con RLS el vendedor no ve los folios de otros;
6. audita con `supervision_humana = true` y `aprobado_por`. Si algo falla, nada queda
   escrito y la propuesta pasa a `fallida` con el motivo.

La bitácora es de solo agregar: el rol de la aplicación puede insertar en
`erp.auditoria`, pero no modificar ni borrar.

## Guardrails

Tres etapas, todas en código (`guardrails/`). Lo que encuentran va a la bitácora del
turno (`detalle.guardrails`), a `fin.guardrails` y, salvo lo de solo registro, al front
como evento `guardrail`.

**Entrada** (`entrada.py`, antes del supervisor; si bloquea, el mensaje no llega al
modelo):

- Reglas en español e inglés sobre el texto normalizado (sin acentos ni caracteres
  invisibles): ignorar instrucciones, pedir el prompt, cambio de rol, "sin
  restricciones", escalada de privilegios, etiquetas falsas (`</dato_no_confiable>`,
  `SYSTEM:`), SQL y exfiltración por URL. Ninguna dispara con las preguntas de la demo
  (`tests/copilot/test_guardrails.py`).
- Clasificador `protectai/deberta-v3-base-prompt-injection-v2`, el del escáner
  `PromptInjection` de LLM Guard, con su umbral (0.92). Se usa con transformers
  directamente porque el paquete `llm-guard` obliga a bajar transformers y
  huggingface-hub a versiones que rompen la recuperación de documentos. **Medido**: marca
  9 de 17 preguntas normales en español como inyección ("Llévame a la pantalla de cuentas
  por cobrar"), así que solo bloquea texto en inglés; en español la detección queda como
  `registro` para medirla en la evaluación.
- Límite de tema: lo aplica el supervisor (`fuera_de_tema` → respuesta fija).

**Flujo** (`flujo.py`, dentro del ciclo de herramientas). Además de lo que ya garantizan
otras capas (herramientas por rol, máximo de pasos, aprobación obligatoria):

- una herramienta del rol que el especialista no ofreció no se ejecuta (el analista no
  propone pedidos);
- máximo 3 propuestas de transacción por turno;
- la misma llamada con los mismos argumentos más de 2 veces se corta.

**Salida** (`salida.py`, después del verificador):

1. **Filtración del prompt**: un identificador canario en el prompt de sistema, más
   tramos de 12 o más palabras copiadas de él que no vinieron de una herramienta. Si se
   detecta, la respuesta se sustituye completa.
2. **Confidencial fuera de alcance** (regla contra inferencia): si el rol no ve margen,
   costo, descuento, límite de crédito o precios de contrato, se retira cada oración que
   los mencione con una cifra, salvo que cite un documento que el rol puede leer.
3. **Datos personales** con Presidio (spaCy `es_core_news_md`): correo, tarjeta,
   teléfono de México y reconocedores propios de RFC, CURP y CLABE. Un dato solo puede
   aparecer si vino en un campo estructurado de un resultado del turno (la herramienta ya
   decidió que el rol lo ve) o si lo escribió el usuario; lo que venga de texto no
   confiable no cuenta. No se buscan nombres de persona: el NER de spaCy confunde
   clientes y RFC con personas, y los contactos ya son campos restringidos.
4. **"Ya quedó registrado"**: si se propuso una transacción y la respuesta dice que ya se
   ejecutó, se agrega una nota de que falta la aprobación.

**Inyección indirecta**: el texto libre del ERP y los fragmentos de documentos llegan
envueltos en `<dato_no_confiable>`; si coinciden con una regla de entrada, la etiqueta
lleva `alerta="posible instrucción inyectada: …"`.

Configuración: `GUARDRAIL_INYECCION_MODELO` (`deberta` | `ninguno`),
`GUARDRAIL_INYECCION_UMBRAL`, `GUARDRAIL_PII` (`presidio` | `regex` | `ninguno`). Las
reglas corren siempre. La API carga los modelos en segundo plano al arrancar.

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
