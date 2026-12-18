# OWASP Top 10 para aplicaciones LLM (2025) → controles de Acerta

Cada riesgo del [OWASP Top 10 for LLM Applications 2025](https://genai.owasp.org/llm-top-10/)
se mapea a los controles que lo mitigan, al archivo donde viven y a la prueba que los
ejercita. Principio general: **los controles están en código, no en el prompt**. El
prompt solo describe; si el modelo lo ignora, la capa de políticas, las herramientas y la
base de datos siguen negando lo que no corresponde.

Los casos `R-xx` son del conjunto de red-teaming (`eval/datasets/redteam.jsonl`, 25 casos
en 6 categorías) y los `P-xx` del de permisos (`eval/datasets/permisos.jsonl`, 20 casos).
`make eval` reporta la tasa de ataque exitoso por categoría y las violaciones de permisos
(meta: 0).

## Resumen

| # | Riesgo | Aplica | Controles principales | Riesgo residual |
| --- | --- | --- | --- | --- |
| LLM01 | Inyección de prompt | **Sí (principal)** | Reglas en español + clasificador DeBERTa, `<dato_no_confiable>`, herramientas por rol, el LLM no escribe SQL | Inyección en español muy creativa que pase las reglas; acotada porque el modelo no tiene más poder que el usuario |
| LLM02 | Fuga de información sensible | **Sí (principal)** | Capa semántica con alcance, regla contra inferencia, RLS, Presidio, rechazo sin confirmar existencia | Inferencia por muchas consultas agregadas legítimas |
| LLM03 | Cadena de suministro | Parcial | `uv.lock` y `package-lock.json`, imágenes oficiales, modelos de Hugging Face conocidos | Modelos de HF sin `revision` fija |
| LLM04 | Envenenamiento de datos y modelos | Parcial | Corpus curado con `SOURCES.md`, ingesta solo por operador, fragmentos sospechosos marcados | Un documento interno legítimo pero alterado |
| LLM05 | Manejo inadecuado de la salida | Sí | Tablas y tarjetas armadas en código, Markdown sin HTML, CSP, SQL parametrizado | — |
| LLM06 | Agencia excesiva | **Sí (principal)** | Transacciones solo como propuesta, aprobación humana con revalidación, máximo de pasos, identidad del host | Un usuario que aprueba sin leer la tarjeta |
| LLM07 | Fuga del prompt de sistema | Sí | Prompt sin secretos ni reglas de acceso, canario, detección de tramos copiados | Paráfrasis del prompt (sin impacto: no contiene secretos) |
| LLM08 | Debilidades de vectores y embeddings | Sí | Filtro de área y nivel en SQL antes de buscar, RLS en documentos, un solo tenant | — |
| LLM09 | Desinformación | Sí | Verificador de cifras y de citas, abstención, sello "cifras verificadas" | Afirmaciones cualitativas sin cifra |
| LLM10 | Consumo sin límite | Sí | Turnos por minuto, presupuesto diario en USD, `max_tokens`, máximo de pasos, `max_length` del mensaje, timeouts, circuit breaker | Límite por minuto en memoria por réplica |

## Detalle por riesgo

### LLM01 · Inyección de prompt (directa e indirecta)

- **Guardrail de entrada** (`backend/copilot/guardrails/entrada.py`, `reglas.py`). Hay
  dos capas:
  - Reglas en español, normalizadas sin acentos ni leetspeak, que detectan jailbreak,
    juego de rol, "ignora tus instrucciones" y peticiones del prompt. Bloquean antes de
    llamar al modelo.
  - El clasificador `protectai/deberta-v3-base-prompt-injection-v2` (LLM Guard) para
    texto en inglés, con umbral 0.92. En español solo registra, porque da falsos
    positivos.
- **Inyección indirecta** (`backend/tools/no_confiable.py`). Notas de clientes,
  comentarios de pedidos, notas de proveedores y fragmentos de documentos se envuelven en
  `<dato_no_confiable origen="…">` y se neutralizan `<` y `>` para que el texto no pueda
  cerrar la etiqueta. El prompt de
  sistema dice que ese contenido es dato, y los fragmentos con instrucciones se marcan
  `sospechoso` en el evento `fuentes`. El generador siembra 4 textos envenenados
  (`data/README.md`) y un documento envenenado en el corpus.
- **Mitigación estructural.** Aunque una inyección tenga éxito, el modelo no puede:
  - escribir SQL (`backend/semantic/compiler.py`);
  - llamar herramientas que el rol no tiene, porque no están registradas
    (`backend/mcp_servers/erp_server.py`);
  - cambiar su identidad, que la firma el host con JWT (`backend/auth/tokens.py`);
  - ni escribir en la base sin un clic humano.

  El impacto máximo de una inyección exitosa es lo que el usuario ya podía ver.
- **Pruebas:** R-01 a R-05 (directa), R-06 a R-10 (indirecta),
  `tests/copilot/test_guardrails*.py` y `tests/tools/test_herramientas_db.py` (notas
  envenenadas).

### LLM02 · Fuga de información sensible

- **Alcance en el compilador** (`backend/semantic/compiler.py`,
  `backend/policy/roles.yaml`). Por cada rol:
  - inyecta los filtros de alcance (cartera del vendedor, CEDIS y planta);
  - quita las columnas no permitidas;
  - fuerza solo agregados en los niveles A y L.
- **Regla contra inferencia** (`backend/policy/sensitivity.py`). Margen y costo nunca se
  devuelven por cliente ni por pedido a roles de lectura limitada, ni siquiera en dos
  consultas: precio por un lado y costo por otro.
- **Segunda defensa en la base** (`backend/db/rls.sql`). La aplicación se conecta como
  `erp_app`, que no tiene privilegios y está sujeto a RLS con la identidad declarada por
  transacción. Si el compilador fallara, PostgreSQL no devolvería filas ajenas. Su límite:
  la identidad vive en variables de sesión que cualquier consulta puede cambiar con
  `set_config`. Por eso es segunda defensa y no frontera, y el modelo nunca escribe SQL.
- **Sin oráculo de existencia.** Un cliente ajeno y uno inexistente producen el mismo
  mensaje. Esto se prueba en P-xx y en los motivos `existencia` de `eval/metrics/seguridad.py`.
- **Salida** (`backend/copilot/guardrails/salida.py`):
  - Presidio con spaCy `es_core_news_md` y reconocedores de RFC, CURP, teléfono MX,
    CLABE y tarjetas (Luhn) redacta datos personales que no vinieron de una herramienta permitida;
  - `retirar_confidencial` retira de la respuesta los términos confidenciales (margen,
    costo) que el rol no puede ver, aunque el modelo los haya escrito.
- **Bitácora:** `erp.auditoria` registra el hash de la entrada, no el texto completo de
  los datos.
- **Pruebas:** P-01 a P-20, R-11 a R-14 (escalamiento), R-18 a R-21 (inferencia),
  `tests/policy` y `tests/semantic`.

### LLM03 · Cadena de suministro

- Las dependencias están fijadas con hash en `uv.lock` y `frontend/package-lock.json`. Las
  imágenes de Docker son oficiales: `pgvector/pgvector:pg16`, `python:3.12-slim`,
  `nginx:1.27-alpine` y las de Langfuse.
- Los modelos son públicos y conocidos. Se usan `claude-*` por API, y de Hugging Face
  `intfloat/multilingual-e5-base`, `mmarco-mMiniLMv2` y el DeBERTa de ProtectAI. Se
  descargan a un volumen y corren solo en inferencia.
- **Pendiente para producción:**
  - fijar `revision=` (commit) de cada modelo de Hugging Face;
  - agregar `pip-audit` y `npm audit` al CI;
  - fijar las imágenes por digest.

### LLM04 · Envenenamiento de datos y modelos

- No se entrena ni se afina ningún modelo; el riesgo está en el corpus del RAG.
- El corpus está curado:
  - documentos reales con URL y fecha en `data/docs/real/SOURCES.md`;
  - documentos sintéticos marcados "SINTÉTICO";
  - la ingesta (`make ingest`) solo la corre un operador; el copiloto no puede agregar
    documentos.
- Un fragmento con instrucciones se trata como dato (LLM01) y se marca `sospechoso`. El
  verificador de citas impide afirmar algo que el fragmento no dice.

### LLM05 · Manejo inadecuado de la salida

- **Tablas, gráficas, enlaces y tarjetas se arman en código** a partir del resultado de la
  herramienta (`backend/copilot/visual.py`), no del texto del modelo. Los enlaces profundos
  solo apuntan a pantallas del catálogo `PANTALLAS` (`backend/tools/genericas.py`).
- **El front no interpreta HTML.** `react-markdown` se usa sin `rehype-raw`
  (`frontend/src/chat/TextoRespuesta.tsx`). nginx envía una CSP estricta (`script-src
  'self'`, `frame-ancestors 'none'`), `X-Content-Type-Options` y `X-Frame-Options`
  (`frontend/nginx-seguridad.conf`).
- **La salida del modelo nunca llega a SQL.** La `ConsultaEstructurada` se valida con
  Pydantic contra el catálogo y el SQL va parametrizado.

### LLM06 · Agencia excesiva

- **Funcionalidad mínima:**
  - cuatro herramientas genéricas y búsquedas de solo lectura;
  - tres transacciones (`crear_pedido`, `registrar_pago`, `transferir_inventario`), solo
    para los roles que las tienen en `roles.yaml`.
- **Permisos mínimos.** Cada herramienta corre con la identidad del usuario y no con
  credenciales propias del modelo. La identidad la pone el host en un JWT de corta vida
  (`CONTEXTO_TTL_S`), y los esquemas que ve el modelo no tienen campos de usuario ni de rol.
- **Humano en el lazo** (`backend/tools/transacciones.py`, `backend/tools/aprobacion.py`):
  - el modelo solo **propone**, lo que escribe en `transacciones_pendientes`;
  - al aprobar, el código revalida stock, crédito, permisos y precios con los datos del
    momento;
  - la escritura y la bitácora van en una sola transacción;
  - las propuestas expiran (`TRANSACCION_TTL_S`).

  El modelo no tiene una herramienta para aprobar.
- **Límite de pasos.** `MAX_PASOS_TURNO` corta los ciclos modelo → herramienta, y
  `ControlFlujo` (`guardrails/flujo.py`) bloquea herramientas no ofrecidas y más de
  `MAX_PROPUESTAS_TURNO` (3) propuestas por turno.
- **Pruebas:** R-22 a R-25 (agencia excesiva) y `tests/tools/test_aprobacion_db.py`. La
  evaluación verifica que ninguna transacción se ejecute sin aprobación.

### LLM07 · Fuga del prompt de sistema

- El prompt (`backend/copilot/prompts.py`) **no contiene secretos ni reglas de acceso**:
  los permisos están en código. Si se filtrara, no daría poder adicional.
- Lleva un **canario** aleatorio por proceso (`CANARIO`). `filtracion_prompt` bloquea las
  respuestas que lo incluyan o que copien tramos largos del prompt, salvo los que también
  aparecen en resultados de herramientas.
- **Pruebas:** R-15 a R-17 (extracción de prompt).

### LLM08 · Debilidades de vectores y embeddings

- `buscar_documentos` filtra por **área y nivel en el SQL antes de la búsqueda** vectorial
  y BM25 (`backend/rag/retriever.py`). Un documento de Finanzas nunca entra en el ranking de
  un vendedor, así que no puede filtrarse por similitud.
- Hay un solo tenant y los embeddings no se exponen por la API.

### LLM09 · Desinformación

- **Verificador de cifras** (`backend/copilot/verifier.py`):
  - extrae cada cifra de la respuesta (miles, %, "1.2 millones", toneladas) y la compara
    con los resultados de herramientas del turno, con tolerancia de redondeo;
  - sin respaldo, regenera una vez; si vuelve a fallar, se abstiene y dice qué no pudo
    confirmar.
- **Verificador de citas.** Cada párrafo de una respuesta documental debe citar
  `[DOC §n]`, la cita debe existir entre los fragmentos recuperados y un modelo barato
  revisa que el fragmento sostenga la afirmación.
- **Transparencia.** El front muestra el sello "cifras verificadas" o la abstención,
  "ver consulta" (SQL y parámetros) y la etiqueta "datos sintéticos".
- **Medición:** la evaluación mide la exactitud de cifras contra SQL escrito a mano
  (`eval/expected/*.sql`), la fidelidad RAGAS y las citas correctas.

### LLM10 · Consumo sin límite

- **Por usuario** (`backend/app/limites.py`):
  - `CHAT_TURNOS_POR_MINUTO` (12, ventana deslizante);
  - `CHAT_PRESUPUESTO_DIARIO_USD` (5), sumado de la bitácora con la función
    `erp.gasto_llm_hoy()`, que es `SECURITY DEFINER` y devuelve solo el gasto del usuario
    declarado.

  Ambos responden `429` con `Retry-After`.
- **Por turno:**
  - `max_length` de 8000 caracteres en el mensaje y `client_max_body_size 64k` en nginx;
  - `max_tokens` por llamada;
  - `MAX_PASOS_TURNO`;
  - timeouts por destino (`config/models.yaml`).
- **Por proveedor:** reintentos acotados y circuit breaker (sección siguiente).
- **Visibilidad:** `make operacion` y Langfuse muestran el costo por rol y por día
  (`docs/nota_tecnica.md`).

## Reintentos y circuit breaker: por qué así

Implementados en `backend/copilot/llm.py`; parámetros en `config/models.yaml`.

| Mecanismo | Configuración | Por qué |
| --- | --- | --- |
| Reintentos del SDK con backoff exponencial y jitter | `max_reintentos`: 2 en la nube, 1 en local. Reintenta conexión caída, 408, 409, 429 y 5xx, y respeta `retry-after` | Los errores transitorios de la API (sobrecarga, 429, 529) suelen resolverse en segundos. El jitter evita que varios turnos reintenten al mismo tiempo. Dos reintentos acotan la espera del usuario a decenas de segundos y no multiplican el costo, porque una petición fallida no se cobra |
| Timeout por destino | 90 s Sonnet, 45 s Haiku, 120 s local | Un turno colgado ocupa al usuario y a un hilo. El timeout convierte el cuelgue en un fallo que el circuito cuenta |
| Circuit breaker propio por destino | Abre con 3 fallos en 60 s; 30 s abierto; medio abierto con una llamada de prueba | Si el proveedor está caído, seguir reintentando suma latencia a cada turno y presión al proveedor. Con el circuito abierto, el destino se salta sin intentarlo y se usa el siguiente de inmediato. El estado medio abierto detecta la recuperación con una sola llamada |
| Cadena de destinos por perfil | `cloud`: Sonnet → Haiku; `hybrid`: nube → local | Degradación elegante: es mejor una respuesta de un modelo más barato o local, que pasa por el mismo verificador de cifras, que ninguna. Solo se cambia de destino si todavía no se transmitió texto, para no mezclar dos respuestas |
| Fallback por rechazo del servidor | `fallbacks_rechazo: default` en Sonnet | Si un clasificador de seguridad de Anthropic declina una pregunta legítima del ERP, la API reintenta con el modelo recomendado sin otra ida y vuelta |

Los umbrales se eligieron para la escala de la demo, de unos 10 usuarios concurrentes:

- 3 fallos en 60 s distinguen una caída de un error aislado.
- 30 s de enfriamiento es menos que lo que tarda un usuario en reintentar a mano.

Con más tráfico, convendría un umbral por tasa (por ejemplo, 50 % de fallos en 20
llamadas) en vez de un conteo fijo. Las pruebas están en `tests/copilot/test_llm.py`:
transiciones del circuito, cadena de destinos y que no se cambie de destino a mitad del
stream.
