# Acerta — copiloto del ERP (TC3094)

> English version: [README.md](README.md).

**Acerta** (acero + acertar) es un copiloto conversacional embebido en un ERP web. Dentro
de la app, el copiloto es **Vera**, la asistente a la que el usuario le escribe. Responde, analiza, navega, arma tu tablero de inicio y propone transacciones usando
solo los datos de la empresa, con los permisos del usuario que pregunta. La demo usa el catálogo y los documentos públicos de TYASA; **todos los datos
transaccionales son sintéticos y no representan cifras de TYASA**.

**Demo de 90 s en video** (subtítulos en inglés): [youtu.be/puRpk-OCiDM](https://youtu.be/puRpk-OCiDM).

## Entregas

| Evidencia | Documento | Contenido |
| --- | --- | --- |
| 1 | [`docs/evidencia1/nota_tecnica.pdf`](docs/evidencia1/nota_tecnica.pdf) ([Markdown](docs/evidencia1/nota_tecnica.md)) | Nota técnica de despliegue y costos (2 páginas) |
| 1 | [`docs/evidencia1/evaluacion.md`](docs/evidencia1/evaluacion.md) | Conjunto de prueba, métricas automáticas, evaluación humana e interpretación |
| 1 | [`eval/reports/`](eval/reports/) y [`eval/human/agregado.md`](eval/human/agregado.md) | Resultados de la corrida final y de la evaluación humana |
| 1 | [`docs/owasp_mapping.md`](docs/owasp_mapping.md) | Guardrails, reintentos y circuit breaker, justificados por riesgo |
| 2 | [`docs/evidencia2/caso_negocio.md`](docs/evidencia2/caso_negocio.md) | TCO, beneficios, ROI, VPN, periodo de recuperación, sensibilidad, madurez y plan de adopción |
| 2 | [`docs/evidencia2/gobernanza.md`](docs/evidencia2/gobernanza.md) | AI Act, LFPDPPP y GDPR, sesgos, auditoría, políticas de uso y comunicación de riesgos |

El modelo financiero se recalcula con `uv run python docs/evidencia2/caso_negocio.py`.

## Otros documentos

| Documento | Contenido |
| --- | --- |
| [`docs/ERPCopilot_DesignDocument.md`](docs/ERPCopilot_DesignDocument.md) | Diseño: alcance, roles, arquitectura, diferenciadores |
| [`docs/nota_tecnica.md`](docs/nota_tecnica.md) | Versión extendida de la nota técnica, con diagrama de arquitectura y detalle de configuración |
| [`docs/owasp_mapping.md`](docs/owasp_mapping.md) | OWASP Top 10 para LLM → controles; reintentos y circuit breaker |
| [`docs/demo.md`](docs/demo.md) | Guion de la demo y plan B |
| [`docs/api.md`](docs/api.md) | Contrato de la API (SSE del chat, transacciones, pantallas) |
| [`eval/README.md`](eval/README.md) | Evaluación y red-teaming: conjuntos, métricas, reporte |
| [`docs/writeups/semantic-layer-vs-text-to-sql.md`](docs/writeups/semantic-layer-vs-text-to-sql.md) | Write-up (en inglés): capa semántica contra text-to-SQL, con el experimento en [`eval/experimentos/text_to_sql/`](eval/experimentos/text_to_sql/) |

Estado: Evidencias 1 y 2 completas.

## Qué hace

- **Cuatro tipos de pregunta:**
  - informativa: documentos con citas `[DOC §n]`;
  - analítica: tabla, gráfica y "ver consulta";
  - navegacional: enlace a la pantalla ya filtrada;
  - transaccional: tarjeta que solo se ejecuta tras el clic.
- **9 roles de demo** con permisos aplicados en código y en PostgreSQL (RLS). El modelo
  nunca escribe SQL: produce una consulta estructurada que compila la capa semántica.
- **Verificador de cifras y citas**, guardrails de entrada, flujo y salida, y bitácora de
  auditoría.
- **Tres perfiles de modelo:** nube (Claude), local (Ollama) e híbrido.

## Requisitos

| Para | Necesitas |
| --- | --- |
| Correr todo en Docker (recomendado) | Docker con Compose v2, ~6 GB de RAM libres para Docker y ~8 GB de disco. **No requiere GPU** |
| Desarrollar | Además [uv](https://docs.astral.sh/uv/) (instala Python 3.12 solo) y Node.js 20+ para el front |
| El copiloto en modo nube | Una API key de Anthropic ([console.anthropic.com](https://console.anthropic.com)) |
| Modo local o híbrido | [Ollama](https://ollama.com) ≥ 0.14 y una GPU con ~12 GB de VRAM para `qwen3:14b` |

Sin API key, todo funciona (pantallas del ERP, datos, pruebas) excepto las respuestas del
copiloto, que muestran un error claro.

## Instalación desde cero (Docker)

```bash
git clone https://github.com/AyrtonSoler/ERPCopilot.git
cd ERPCopilot
cp .env.example .env           # edita .env y pon ANTHROPIC_API_KEY=sk-ant-...
make docker-up                 # construye y levanta base, API y front (5-10 min la 1a vez)
make docker-seed               # datos sintéticos + documentos del RAG (descarga ~1.5 GB de modelos la 1a vez)
```

Abre **http://localhost:8080**, elige un usuario y pregunta en el panel del copiloto.

Sin `make` (por ejemplo en Windows sin WSL), los mismos comandos son:

```bash
docker compose up -d --build
docker compose run --rm api python -m data.generator.seed
docker compose run --rm api python -m backend.rag.ingest
```

El primer turno del copiloto tarda más, porque descarga el clasificador de inyección
(~740 MB) y los modelos de Presidio. Quedan en el volumen `modelos`, así que pasa solo una
vez.

Para detener: `docker compose down`. Para borrar también los datos: `docker compose down -v`.

## Instalación para desarrollo (sin Docker para la app)

```bash
cp .env.example .env           # ANTHROPIC_API_KEY
make setup                     # dependencias de Python (uv) y del front (npm)
make db                        # solo PostgreSQL + pgvector en Docker
make seed                      # datos sintéticos (semilla 42) + 23 validaciones
make ingest                    # documentos del RAG
make chat USUARIO=cfo          # copiloto en la terminal (/pendientes, /aprobar <id>)
make api                       # en otra terminal: API en http://localhost:8000
make front                     # en otra terminal: front en http://localhost:5173
make test && make lint
```

## Cuentas de demo

No hay contraseñas: el selector de usuario simula el SSO y la API firma la sesión con JWT.

| Usuario | Persona (ficticia) | Rol | Alcance |
| --- | --- | --- | --- |
| `ceo` | Ana Torres Villalobos | CEO | Las cinco áreas, solo agregados |
| `cfo` | Ricardo Méndez Ortiz | CFO | Finanzas completa; demás áreas en agregados (margen por línea incluido) |
| `coo` | Patricia Salas Ramírez | COO | Operaciones, producción y compras completas; ventas en agregados |
| `gerente.comercial` | Jorge Castillo Peña | Gerente comercial | Ventas de todos los vendedores; crea pedidos |
| `vendedor` | Luis Herrera Domínguez | Vendedor | Solo su cartera (~15 clientes); crea pedidos |
| `jefe.almacen` | Mariana Ruiz Cárdenas | Jefe de almacén | CEDIS Silao; transfiere inventario |
| `analista.finanzas` | Daniela Ochoa Flores | Analista de finanzas | Finanzas completa; registra pagos |
| `jefe.produccion` | Héctor Aguilar Montes | Jefe de producción | Planta Ixtaczoquitlán |
| `comprador` | Sofía Navarro León | Comprador | Compras y proveedores |

La matriz completa está en `backend/policy/roles.yaml` y la demo paso a paso en
[`docs/demo.md`](docs/demo.md).

## Modos de modelo: nube, local, híbrido

Se elige con `LLM_PROFILE` en `.env`. Los perfiles están en `config/models.yaml`.

| `LLM_PROFILE` | Qué usa | Cuándo |
| --- | --- | --- |
| `cloud` (por omisión) | Claude Sonnet 5.5 (respuesta) y Haiku 5.5 (clasificación), cada uno respaldo del otro | Cualquier máquina; solo requiere la API key |
| `local` | `qwen3:14b` en Ollama para todo | Datos que no salen de la red; requiere GPU |
| `hybrid` | Clasificación en local; respuesta en la nube, y en local si la nube cae | Menor costo con la calidad de la nube |

Para usar local o híbrido:

```bash
ollama pull qwen3:14b
# .env:
LLM_PROFILE=hybrid
OLLAMA_BASE_URL=http://localhost:11434               # con make api / make chat
# OLLAMA_BASE_URL=http://host.docker.internal:11434  # si la API corre en Docker
```

## Evaluación

```bash
make eval MODEL=cloud              # 134 casos; ~4-8 USD con la API de Anthropic
make eval MODEL=cloud CONJUNTOS=permisos,redteam LIMITE=5 SIN_JUEZ=1   # corrida corta y barata
make eval-comparar                 # nube vs local vs híbrido (con la última corrida de cada uno)
make eval-humana                   # 20 respuestas + plantillas para 2-3 evaluadores
make eval-humana-agregar           # promedio y alfa de Krippendorff
```

El reporte queda en `eval/reports/<modelo>_<fecha>.md`, con tablas e interpretación.
Conjuntos, métricas y detectores de ataque: [`eval/README.md`](eval/README.md).

## Operación y observabilidad

- **Límites por usuario:**
  - `CHAT_TURNOS_POR_MINUTO`, 12 por omisión;
  - `CHAT_PRESUPUESTO_DIARIO_USD`, 5 por omisión.

  Al agotarse, la API responde 429 y el front muestra el motivo.
- **Bitácora:** cada turno guarda en `erp.auditoria` los tokens, el costo, los modelos, la
  latencia, la decisión, el veredicto del verificador y los guardrails que actuaron.
  `make operacion DIAS=7` lo resume por rol (costo por consulta, p50/p95, bloqueos y
  transacciones).
- **Langfuse (opcional):** `make observabilidad` levanta Langfuse v4 en
  http://localhost:3000 (~2 GB de RAM más) con un proyecto y llaves de demo. Para enviar
  trazas, descomenta las tres variables `LANGFUSE_*` de `.env`; el usuario de Langfuse es
  `admin@erpcopilot.local` / `erpcopilot-demo`. Cada turno llega como una traza con las
  llamadas al modelo (tokens y costo), las herramientas, los guardrails y el verificador.
- **Producción:** `ENTORNO=produccion` hace que la API se niegue a arrancar con secretos de
  demo, contraseñas por omisión de la base o CORS abierto.

## Estructura

```
backend/
  app/          API FastAPI: sesión, /chat (SSE), transacciones, pantallas, límites
  copilot/      grafo LangGraph, especialistas, guardrails, verificador, capa LLM, bitácora
  policy/       roles.yaml y matriz de acceso; sensibilidad de columnas
  semantic/     capa semántica: ConsultaEstructurada → SQL parametrizado
  packs/        paquetes de dominio (ventas, operaciones, finanzas, producción, compras)
  mcp_servers/  servidores MCP del ERP y de documentos
  rag/          ingesta y recuperación híbrida (BM25 + e5 + reranker)
  db/           esquema, RLS, sesión con identidad
data/           generador sintético (semilla fija) y documentos del RAG
eval/           conjuntos, métricas, reportes, evaluación humana
frontend/       PWA React + Vite + TypeScript + Tailwind + ECharts
docs/           diseño, nota técnica, OWASP, demo, contrato de API
```

Más detalle por componente:

- [`data/README.md`](data/README.md): datos y anomalías sembradas;
- [`backend/semantic/README.md`](backend/semantic/README.md): capa semántica y RLS;
- [`backend/rag/README.md`](backend/rag/README.md): RAG y verificador;
- [`backend/copilot/README.md`](backend/copilot/README.md): orquestador;
- [`backend/mcp_servers/README.md`](backend/mcp_servers/README.md): servidores MCP;
- [`frontend/README.md`](frontend/README.md): front.

## Problemas comunes

| Síntoma | Causa y solución |
| --- | --- |
| `port is already allocated` en 5432, 8000 u 8080 | Otro servicio usa el puerto. Cambia `POSTGRES_PORT` en `.env` (y el puerto en `DATABASE_URL` y `APP_DATABASE_URL`), o detén el otro servicio |
| El copiloto responde "no está disponible" o un error de autenticación | Falta `ANTHROPIC_API_KEY` en `.env`, o es inválida. Tras editar `.env` en Docker: `docker compose up -d api` |
| `make seed` falla con "connection refused" | La base no ha terminado de arrancar. Espera unos segundos tras `make db` |
| El primer turno tarda más de un minuto | Descarga inicial de modelos (clasificador, Presidio). Para una demo sin descargas: `GUARDRAIL_INYECCION_MODELO=ninguno` y `GUARDRAIL_PII=regex` |
| Docker se queda sin memoria con Langfuse | Langfuse pide ~2 GB más. Súbele memoria a Docker Desktop o no uses el perfil `observability` |
| `make ingest` es lento o sin internet | `RAG_EMBEBEDOR=hash make ingest` carga los documentos sin modelos, con menor calidad de búsqueda |
