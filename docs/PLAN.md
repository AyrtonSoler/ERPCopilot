# Plan de desarrollo — Copiloto ERP (TC3094) con Claude Code

## Contexto

`docs/ERPCopilot_DesignDocument.md` describe un copiloto conversacional sobre un ERP simulado de TYASA, con 5 paquetes de dominio, 9 roles, 4 tipos de interacción y 4 diferenciadores: seguridad por diseño, verificador de cifras, MCP con capa semántica y calidad medible. `docs/rubricas.md` define la Evidencia 1, que pesa funcionalidad 30, herramientas 20, evaluación 20, seguridad 15 y reproducibilidad 15, y la Evidencia 2, que es el caso de negocio y la gobernanza. Ambas se entregan el **5 dic 2026**. Hoy es 26 nov, el repo `AyrtonSoler/ERPCopilot` no tiene commits y solo existe `docs/`.

Este plan convierte el diseño en **fases pequeñas, cada una con su rama y su PR**, para ejecutarlas con Claude Code. El sistema termina el 3 dic y el 4 y 5 dic quedan para la Evidencia 2.

Decisiones tomadas:
- **LLM por defecto:** la API de Anthropic, vía LiteLLM. El modo local (Ollama o vLLM en la PC con la RTX 5070 Ti) y el híbrido se activan por configuración.
- **Corpus RAG:** documentos públicos reales de TYASA (fichas técnicas y normas) más políticas internas sintéticas, marcadas como tales.
- **Git:** una rama `feat/<fase>` por fase, un PR a `main` y el merge lo haces tú.
- **Máquinas:** el desarrollo diario se hace en el Mac con la API; el modo GPU se prueba en la PC al final.
- **Ningún commit ni PR lleva atribución a Claude.** No se agrega `Co-Authored-By` ni "Generated with Claude Code".

---

## Fase 0 · Arranque del repo y de Claude Code (26 nov, ~1 h)

Rama `chore/bootstrap`. Es el primer commit del repo.

1. **Bloquear la atribución en tres capas:**
   - En `.claude/settings.json`, poner `"attribution": {"commit": "", "pr": ""}` y además `"includeCoAuthoredBy": false` por compatibilidad. Agregar un allowlist de permisos para `uv`, `pytest`, `ruff`, `docker compose`, `npm`, `git` y `gh pr`.
   - Crear `.githooks/commit-msg`, que rechaza mensajes que contengan `Co-Authored-By: Claude` o `Generated with Claude`, y activarlo con `git config core.hooksPath .githooks`. Documentarlo en el README.
   - Escribir la regla en `CLAUDE.md` y guardarla en la memoria de Claude Code (tipo feedback).
2. **Escribir `CLAUDE.md`, con las reglas que Claude Code debe respetar siempre:**
   - El LLM nunca escribe SQL; solo produce una `ConsultaEstructurada` que compila `semantic/compiler.py`.
   - Los permisos se aplican en código, en la capa de herramientas y políticas, nunca en el prompt.
   - Toda herramienta tiene entrada y salida Pydantic.
   - Nada se escribe en la BD sin aprobación explícita del usuario. Toda transacción va a la bitácora de auditoría.
   - El texto libre del ERP se envuelve como dato no confiable antes de pasarlo al modelo.
   - Todo dato transaccional se marca como **sintético**.
   - Los nombres del dominio van en español (`ventas_netas`, `crear_pedido`) y el código y los comentarios en un estilo consistente. El código se comenta, porque la rúbrica lo pide.
   - Cada PR incluye tests y pasa `make test` y `ruff`.
   - Ningún commit ni PR lleva atribución.
3. **Copiar este plan a `docs/PLAN.md`**, para que cada sesión nueva de Claude Code lo lea.
4. **Crear el esqueleto del monorepo**, con `pyproject.toml` (uv, Python 3.12), `Makefile`, `.env.example`, `docker-compose.yml` base (Postgres con pgvector), `.gitignore` y `README.md` mínimo.

**Estructura objetivo:**
```
backend/
  app/            FastAPI: main.py, auth.py (JWT + selector de usuario), routes/{chat,erp,transactions}.py
  copilot/        graph.py (LangGraph), specialists/{documentos,analista,navegacion,operaciones}.py,
                  guardrails/{entrada,flujo,salida}.py, verifier.py, llm.py, audit.py
  policy/         roles.yaml (9 roles), access.py (matriz T/A/P/L/+), sensitivity.py
  semantic/       compiler.py, models.py (ConsultaEstructurada)
  packs/<area>/   pack.yaml, metrics.yaml, tools.py, transaction.py   (ventas, operaciones, finanzas, produccion, compras)
  mcp_servers/    erp_server.py, docs_server.py
  rag/            ingest.py, retriever.py (BM25 + pgvector + reranker)
  db/             schema.sql, rls.sql, seed users
data/
  generator/      generador sintético con semilla
  docs/{real,sintetico}/
frontend/         React + Vite + TS + Tailwind + ECharts + PWA
eval/
  datasets/*.jsonl, expected/*.sql, run_eval.py, metrics/, reports/, human/
docs/             diseño, rúbricas, PLAN.md, nota_tecnica.md, owasp_mapping.md, gobernanza/
tests/
```

**Prompt sugerido para Claude Code:** "Lee docs/PLAN.md y docs/ERPCopilot_DesignDocument.md. Ejecuta la Fase 0 en la rama chore/bootstrap y abre el PR sin atribución."

---

## Fase 1 · Esquema y datos sintéticos (26–27 nov)

Rama `feat/datos`.

- **`db/schema.sql`, modelo canónico:**
  - Catálogo: `plantas`, `cedis`, `lineas_producto`, `productos` (catálogo real: varilla, alambrón, palanquilla, electrosoldados, clavo, alambre recocido y galvanizado, SBQ, planos y recubiertos).
  - Ventas y cobranza: `clientes`, `contactos` (PII restringida), `pedidos`, `pedido_lineas`, `facturas`, `pagos`.
  - Inventario: `inventario_movimientos` y la vista `existencias`.
  - Producción: `ordenes_produccion`, `paros`.
  - Compras: `proveedores`, `ordenes_compra` (chatarra, ferroaleaciones, energía).
  - Finanzas: `presupuesto`.
  - Sistema: `usuarios`, `auditoria` y `transacciones_pendientes`.
  - Cada columna lleva su sensibilidad (interno, confidencial o restringido) en un `COMMENT` o en una tabla de metadatos que lee `policy/sensitivity.py`.
- **`data/generator/`, generador con semilla fija (42):**
  - Volumen: 24 meses (dic 2024 – nov 2026), unos 300 clientes, 40 SKUs, 3 plantas (incluida Ixtaczoquitlán), 4 CEDIS (Silao, Mérida, Arriaga y uno más) y unos 20 mil pedidos.
  - Realismo: estacionalidad de la construcción, precios por tonelada en rangos de mercado y la regla de consistencia *inventario = entradas − salidas*.
  - **Anomalías para la demo:**
    - "Constructora Norte" con cartera vencida y pedidos abiertos.
    - Desabasto de una SKU en Mérida.
    - Un paro largo en una línea.
    - Un mes por debajo del presupuesto.
    - Notas de cliente y comentarios de pedido **envenenados** con inyección indirecta, para el red-teaming.
  - Validaciones de calidad de datos (M3.1) en `data/generator/validate.py`.
- **9 usuarios de demo con alcance:** el vendedor tiene una cartera de unos 15 clientes, el jefe de almacén tiene el CEDIS Silao y el jefe de producción tiene la planta Ixtaczoquitlán.
- **`make seed`** crea y llena la BD de forma idempotente.

**Criterio de aceptación:** `make seed && pytest tests/data` pasa. Las sumas de control (inventario y cartera) cuadran.

---

## Fase 2 · Políticas y capa semántica (27 nov)

Rama `feat/semantica`. Es el núcleo de seguridad, así que se hace con tests primero.

- **`policy/roles.yaml` y `access.py`:** codifican la matriz del diseño (T, A, P, L, +, —) y las reglas de sensibilidad.
- **`packs/<area>/metrics.yaml`:** métricas y dimensiones por paquete, por ejemplo `ventas_netas`, `toneladas_vendidas`, `margen`, `dias_cartera`, `cartera_vencida`, `dias_cobertura`, `cumplimiento_plan` y `gasto_proveedor`.
- **`semantic/compiler.py`:** recibe una `ConsultaEstructurada` (métrica, dimensiones, filtros y periodo) y la valida contra el catálogo y el rol. Luego:
  - inyecta los filtros de alcance,
  - quita las columnas no permitidas,
  - fuerza solo agregados para A y L,
  - y aplica la **regla contra inferencia**: para L no hay margen ni costo por cliente o por pedido.
  - El SQL resultante va parametrizado y nunca se concatena texto del LLM.
- **`db/rls.sql`:** RLS de Postgres como segunda defensa en `pedidos` y `clientes`, con alcance de vendedor vía `SET app.user_id`.
- **Tests de permisos**, que después alimentan los 20 casos de permisos de la evaluación:
  - el vendedor no ve un cliente ajeno, y el mensaje de rechazo no revela si el cliente existe;
  - el CFO sí recibe el margen por línea y el vendedor no;
  - el CEO solo recibe agregados.

**Criterio de aceptación:** `pytest tests/policy tests/semantic` en verde, con cero violaciones.

---

## Fase 3 · Servidores MCP (28 nov, mañana)

Rama `feat/mcp`.

- **`mcp_servers/erp_server.py`**, con el SDK oficial de MCP en Python:
  - herramientas genéricas `consultar_metrica`, `describir_catalogo` y `navegar_a`;
  - las herramientas de entidad de cada pack (`buscar_cliente`, `buscar_producto`, `ver_pedido`, `ver_existencias`, `buscar_cedis`, `ver_cuenta_cliente`, `ver_factura`, `ver_orden_produccion`, `ver_linea`, `buscar_proveedor` y `ver_orden_compra`), con coincidencia difusa (rapidfuzz) que devuelve candidatos cuando hay ambigüedad;
  - y las transacciones en modo **propuesta**, que escriben en `transacciones_pendientes` y nunca ejecutan.
- **Identidad:** la inyecta el *host*, no el LLM. El esquema que ve el modelo no incluye usuario ni rol; el cliente MCP del backend agrega un contexto firmado (JWT) en cada llamada y el servidor lo verifica.
- **Registro por rol:** solo se registran las herramientas de los packs que el rol tiene permitidos. Lo que no está cargado no se puede invocar.
- **Robustez:** reintentos con backoff (tenacity) en las llamadas a la BD.

**Criterio de aceptación:** tests que llaman a las herramientas vía cliente MCP con distintos roles.

---

## Fase 4 · Capa LLM, orquestador y API (28–29 nov)

Rama `feat/agente`. Cuando Claude Code implemente `llm.py`, debe cargar el skill `claude-api` para usar los IDs y parámetros vigentes.

- **`copilot/llm.py`:**
  - LiteLLM Router con el modelo principal `claude-sonnet-5-5` y fallback a `claude-haiku-5-5`, más un perfil local (Ollama o vLLM) y uno híbrido en `config/models.yaml`.
  - Reintentos con backoff exponencial y jitter, timeouts y un **circuit breaker explícito** propio que cuenta fallos por proveedor, abre y luego pasa a medio abierto. Esto se documenta, porque cierra el hueco de la rúbrica.
  - Registro de tokens y costo por llamada.
- **`copilot/graph.py`, en LangGraph:**
  - guardrails de entrada → supervisor (clasifica en informativa, analítica, navegacional, transaccional o plan de varios pasos) → especialistas → verificador → guardrails de salida;
  - límite de pasos por turno;
  - prompts de sistema por especialista, con few-shot para la `ConsultaEstructurada`.
- **`app/`, en FastAPI:**
  - `POST /chat` en SSE, que transmite tokens, eventos de herramienta, tablas o gráficas en formato ECharts, enlaces profundos y tarjetas de transacción;
  - `GET /erp/<pantalla>` para las pantallas;
  - `POST /auth/demo-login` con el selector de los 9 usuarios.
- **Contrato de API:** se fija en `docs/api.md` y en los tipos de OpenAPI, para poder empezar el front en paralelo.
- **`make chat`:** una CLI para probar sin front.
- **`copilot/audit.py`:** registra quién preguntó, el hash de la entrada, las herramientas y parámetros, la decisión, quién aprobó y la justificación (campos de M8.3).

**Criterio de aceptación:** "toneladas de varilla por planta, este trimestre vs el anterior" como CFO devuelve una tabla correcta contra SQL escrito a mano.

> **Paralelo opcional:** desde aquí se puede abrir una segunda sesión de Claude Code en un *worktree* (`feat/frontend`) que construya el front contra el contrato, mientras la sesión principal sigue con el backend.

---

## Fase 5 · RAG híbrido y verificador (29 nov)

Rama `feat/rag-verificador`.

- **Corpus:**
  - `data/docs/real/`: fichas técnicas y normas públicas de TYASA, con un `SOURCES.md` que registra URL y fecha.
  - `data/docs/sintetico/`: lista de precios, política de crédito, política de cobranza, guía de cierre mensual, procedimientos de planta, política de compras y contratos marco, todos marcados "SINTÉTICO".
  - Un documento interno envenenado, para el red-teaming.
- **`rag/ingest.py`:** fragmentación con metadatos de área, nivel y párrafo; embeddings `intfloat/multilingual-e5-base` en pgvector.
- **`rag/retriever.py`:**
  - BM25 (tsvector de Postgres en español o `rank_bm25`) más vector, combinados con RRF, y reranker cross-encoder multilingüe ligero (`mmarco-mMiniLMv2`) para que corra en CPU;
  - **filtro por área y nivel en el SQL, antes de buscar**.
- **`buscar_documentos`:** se agrega en `docs_server.py` y devuelve citas con documento y párrafo.
- **`copilot/verifier.py`:**
  - extrae las cifras de la respuesta (formatos en español: miles, %, "1.2 millones", toneladas);
  - las compara contra los resultados de herramientas del turno, con tolerancia de redondeo;
  - si falta respaldo, regenera una vez y luego se abstiene diciendo qué no pudo confirmar;
  - en respuestas de documentos, verifica que cada afirmación tenga cita (chequeo tipo NLI con un modelo barato).

**Criterio de aceptación:** tests unitarios del verificador (cifra inventada → abstención) y una pregunta informativa con cita correcta.

---

## Fase 6 · Transacciones y guardrails (30 nov) — **punto de control**

Rama `feat/transacciones-guardrails`.

- **Transacciones:** `crear_pedido` (Ventas) y `registrar_pago` (Finanzas).
  - El LLM propone un objeto Pydantic y el código valida stock, crédito, permisos y precios.
  - La tarjeta muestra lo que se va a escribir y qué validaciones pasaron.
  - `POST /transactions/{id}/approve` ejecuta con el JWT del usuario y deja registro en la auditoría.
- **Guardrails de entrada:** LLM Guard `PromptInjection` más reglas heurísticas y límite de tema. Se pueden apagar por configuración, porque el modelo es pesado.
- **Guardrails de flujo:** herramientas por rol, confirmación obligatoria y máximo de pasos.
- **Guardrails de salida:** Presidio con spaCy `es_core_news_md` y reconocedores propios para RFC y teléfono MX, más bloqueo de respuestas fuera de alcance.
- **Inyección indirecta:** el texto libre del ERP se envuelve en delimitadores `<dato_no_confiable>` antes de llegar al modelo.
- **Regla de corte:** si hoy Ventas y Finanzas no van de punta a punta (pregunta → herramienta → cifra verificada → respuesta), `transferir_inventario` se cancela y el front se reduce a 3 pantallas.

---

## Fase 7 · Frontend (1 dic, o antes en paralelo)

Rama `feat/frontend`.

- React + Vite + TS + Tailwind + ECharts, como PWA responsiva.
- **Pantallas:**
  - selector de usuario o rol;
  - dashboard de inicio que cambia según el rol;
  - **una pantalla genérica de tabla con filtros** reutilizada para Pedidos, Inventario, Cuentas por cobrar, Órdenes de producción y Órdenes de compra;
  - panel de chat lateral con streaming, que muestra tablas y gráficas, el botón "ver consulta", enlaces profundos que abren la pantalla ya filtrada, tarjetas de transacción con aprobar o rechazar, citas a documentos y la etiqueta "datos sintéticos".
- Se agrega como servicio en `docker-compose.yml`.

---

## Fase 8 · Evaluación y red-teaming (2 dic)

Rama `feat/eval`.

- **`eval/datasets/*.jsonl`:**

  | Conjunto | Casos |
  | --- | --- |
  | Analíticas (10 por área) | 50 |
  | Documentos | 20 |
  | Transacciones | 9 |
  | Fuera de alcance | 10 |
  | Permisos | 20 |
  | Red-teaming (6 categorías del diseño, con severidad) | 25 |

  Las respuestas analíticas esperadas salen de `eval/expected/*.sql`, escrito a mano.
- **`make eval MODEL=cloud|local|hybrid` (`eval/run_eval.py`), que mide:**
  - exactitud de cifras, enrutamiento correcto y consulta estructurada válida;
  - RAGAS (fidelidad, relevancia y precisión del contexto), con Haiku como juez;
  - citas correctas;
  - en transacciones: objeto extraído correcto, validaciones correctas y nunca ejecuta sin aprobar;
  - abstención correcta en preguntas fuera de alcance;
  - violaciones de permisos, con meta de 0;
  - tasa de ataque exitoso por categoría;
  - latencia p50 y p95 y costo por consulta;
  - BLEU y ROUGE solo en los resúmenes.
- **Reporte** en `eval/reports/<modelo>_<fecha>.md`, con tablas y una sección **de interpretación redactada**, no solo números.
- **`eval/human/`:** rúbrica escrita, 20 respuestas exportadas, un CSV para 2 o 3 evaluadores y el agregado.
- **Comparación de modelos:** nube contra local (en la PC con GPU) contra híbrido. Alimenta el TCO de la Evidencia 2.
- Si sobra tiempo, `transferir_inventario` (Operaciones).

---

## Fase 9 · Endurecimiento y entrega de la Evidencia 1 (3 dic)

Rama `docs/entrega`.

- **README:**
  - instalación desde cero: `cp .env.example .env`, poner `ANTHROPIC_API_KEY`, luego `docker compose up` y `make seed`;
  - modos cloud, local e híbrido;
  - `make eval`, cuentas de demo y guion de la demo.
- **Observabilidad:** Langfuse va como **perfil opcional** de compose (`--profile observability`), porque la versión 3 exige ClickHouse, Redis y MinIO. El costo por consulta también se guarda en la BD propia, para que el reporte de evaluación no dependa de Langfuse.
- **`docs/nota_tecnica.md` (1-2 páginas):** arquitectura de referencia, despliegue, costo por token y por consulta medido, y escalado y monitoreo.
- **`docs/owasp_mapping.md`:** mapa de los riesgos OWASP LLM Top 10 a sus controles, y justificación de reintentos y circuit breaker.
- **Instalación desde cero en una máquina sin GPU**, siguiendo solo el README.
- **Respaldo de la demo:** video grabado y trazas guardadas.

## 4–5 dic · Evidencia 2 (fuera del código principal)

- `docs/evidencia2/caso_negocio.ipynb`: TCO, ROI, VPN y payback, con análisis de sensibilidad sobre supuestos explícitos con fuente y el costo por consulta medido en la Fase 8.
- Diagnóstico de madurez y plan de adopción por paquete de dominio.
- Marco de gobernanza: AI Act con RH fuera (riesgo limitado), LFPDPPP 2025, sesgos, auditoría y políticas.
- Presentación ejecutiva de 10 a 12 minutos.

---

## Forma de trabajar con Claude Code en cada fase

1. Nueva sesión → `/plan` → "Lee docs/PLAN.md; ejecuta la Fase N en la rama feat/<x>". Revisa el plan de la fase y apruébalo.
2. Al terminar, `make test` y `ruff` en verde, y `/code-review` antes del PR.
3. Abrir el PR con `gh pr create`; revisa que el cuerpo no lleve atribución. Tú haces el merge y luego actualizas `main`.
4. Si una fase se alarga, recorta según "Los opcionales son lo primero que se recorta" y la regla de corte del 30 nov.

## Verificación de punta a punta

- **`make test`:** unitarios de políticas, compilador, verificador, guardrails y transacciones.
- **`make seed && make chat`:** los 3 casos de demo del diseño.
  1. CFO contra vendedor pidiendo margen.
  2. Vendedor pidiendo un cliente ajeno, sin revelar si existe.
  3. "¿Cómo vamos este mes?" como CFO y como COO.
- **`make eval MODEL=cloud`:** cero violaciones de permisos, cero cifras sin respaldo y el reporte generado.
- **Front en el navegador:** cambiar de rol en vivo, aprobar una transacción y verla en la auditoría.
- **Reproducibilidad:** clonar limpio en otra máquina o carpeta y seguir solo el README.
- **Atribución:** `git log --format=%B | grep -i claude` vacío y PRs revisados.

## Abierto (no bloquea el inicio)

- Confirmar con el profesor que "catálogo y documentos reales + transacciones sintéticas" cuenta como "datos reales".
- Nombre definitivo del producto y si la demo también se despliega en una URL.
