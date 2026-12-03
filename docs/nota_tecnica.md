# Nota técnica: despliegue y costos — Copiloto ERP

> Evidencia 1, TC3094. Los datos del ERP son sintéticos y no representan cifras de TYASA.

## 1. Arquitectura de referencia

```mermaid
flowchart LR
  U[Usuario<br/>PWA React] -->|HTTPS, JWT de sesión| N[nginx<br/>CSP y cabeceras]
  N -->|/api, SSE| A[API FastAPI<br/>límites por usuario]
  A --> G[Grafo LangGraph<br/>guardrails → supervisor → especialista<br/>→ verificador → guardrails de salida]
  G -->|uso rápido| H[Haiku 5.5]
  G -->|uso principal| S[Sonnet 5.5]
  G -.perfil local/híbrido.-> L[Ollama qwen3:14b<br/>GPU local]
  G -->|MCP + contexto JWT firmado por el host| M[Servidores MCP<br/>ERP y documentos]
  M --> C[Capa semántica<br/>ConsultaEstructurada → SQL parametrizado]
  C --> P[(PostgreSQL 16 + pgvector<br/>rol erp_app con RLS)]
  M --> R[RAG híbrido<br/>BM25 + e5 + reranker]
  R --> P
  A -->|un registro por turno| B[(erp.auditoria<br/>tokens, costo, latencia, decisión)]
  A -.opcional.-> F[Langfuse v4<br/>trazas]
```

Las decisiones que sostienen la seguridad están en código y no en el prompt:

- el modelo nunca escribe SQL;
- solo ve las herramientas de su rol;
- la identidad la firma el host;
- las escrituras requieren aprobación humana con revalidación;
- la base aplica RLS como segunda defensa.

El mapeo completo a riesgos está en [`owasp_mapping.md`](owasp_mapping.md).

**Modelos por perfil** (`config/models.yaml`, variable `LLM_PROFILE`):

| Perfil | Clasificación (rápido) | Respuesta con herramientas (principal) | Uso |
| --- | --- | --- | --- |
| `cloud` (por omisión) | Haiku 5.5 → Sonnet 5.5 | Sonnet 5.5 → Haiku 5.5 | Demo y máquina sin GPU |
| `local` | qwen3:14b | qwen3:14b | Datos que no salen de la planta; costo marginal ~0 |
| `hybrid` | qwen3:14b → Haiku | Sonnet 5.5 → qwen3:14b | Clasificación gratis; la nube responde; local si la nube cae |

Los modelos auxiliares corren en CPU, en el contenedor de la API, y ocupan ~2.2 GB que
se descargan una vez:

- embeddings `multilingual-e5-base`;
- reranker `mmarco-mMiniLMv2`;
- clasificador de inyección DeBERTa;
- Presidio con spaCy.

## 2. Estrategia de despliegue

**Demo y evaluación (hoy).** Un solo `docker compose`:

- `db`: PostgreSQL con pgvector;
- `api`: FastAPI, imagen CPU con torch sin CUDA;
- `front`: nginx que sirve la PWA y reenvía `/api`;
- con `--profile observability`, Langfuse con su propio Postgres, ClickHouse, Redis y MinIO.

Se instala desde cero con el README en una máquina sin GPU. El modo local o híbrido
requiere además Ollama en la PC con RTX 5070 Ti.

**Producción (referencia para una siderúrgica mediana).**

1. **Red:** la API y la base dentro de la red corporativa o una VPC. Solo nginx o un
   balanceador expone HTTPS. SSO (OIDC con el directorio de la empresa) reemplaza el
   selector de usuarios de demo.
2. **Secretos:** en un gestor de secretos. Con `ENTORNO=produccion` la API **se niega a
   arrancar** si detecta los secretos de demo, contraseñas por omisión de la base, CORS
   `*` o límites apagados (`backend/config.py`).
3. **Base:** PostgreSQL administrado con pgvector y respaldos. La aplicación usa el rol
   `erp_app`, sin privilegios y sujeto a RLS. Las migraciones las aplica el operador, no
   la API.
4. **API:** réplicas sin estado detrás del balanceador. Hoy dos piezas viven en memoria
   del proceso y deben pasar a Redis, o usar afinidad de sesión, antes de escalar
   horizontalmente: las conversaciones y el límite por minuto. El presupuesto diario ya
   es global porque se calcula de la bitácora.
5. **Despliegue gradual por paquete de dominio:**
   - primero solo lectura (analítica y documentos) con un grupo piloto;
   - luego las transacciones;
   - cada versión de prompt se compara con `make eval` antes de liberarse, y en Langfuse
     las trazas se etiquetan con el hash de `prompts.py`.

## 3. Costos por token y por consulta

**Precios de lista** (USD por millón de tokens, `config/models.yaml`):

| Modelo | Entrada | Salida | Escritura en caché | Lectura de caché |
| --- | ---: | ---: | ---: | ---: |
| claude-sonnet-5-5 | 2.00 | 10.00 | 2.50 | 0.10 |
| claude-haiku-5-5 | 0.10 | 0.50 | 0.125 | 0.01 |
| qwen3:14b (local) | 0 | 0 | — | — |

El costo local real es el hardware y la energía; se trata en el TCO de la Evidencia 2.

**Cómo se mide.** Cada llamada devuelve su `Uso` (tokens de entrada, salida y caché) y
el enrutador calcula el costo con la tabla anterior (`backend/copilot/llm.py`). El turno
suma sus llamadas y lo guarda en `erp.auditoria.detalle.uso`. De ahí salen tres reportes:

- `make operacion DIAS=7`: costo total, costo por turno y latencia p50/p95 por rol;
- `make eval MODEL=cloud`: costo y latencia por caso y por conjunto;
- Langfuse, si está activo: los mismos datos como trazas.

**Estimación previa**, a partir del tamaño medido de los prompts (caracteres de
sistema, herramientas y mensajes del rol CFO, a ~3.5 caracteres por token). Un turno analítico
típico hace tres llamadas:

1. Haiku clasifica la pregunta: ~0.3 k tokens de entrada.
2. Sonnet llama la herramienta: ~4.5 k de entrada, de los que ~4.3 k son prompt de
   sistema y herramientas.
3. Sonnet redacta la respuesta: ~4.8 k de entrada y ~300 de salida.

El prefijo estable (herramientas y sistema) se marca para caché automática.

| Escenario por turno analítico | Sonnet entrada | Sonnet salida | Haiku | **Total** |
| --- | ---: | ---: | ---: | ---: |
| Sin caché | 9.3 k × 2.00 = 0.0186 | 0.4 k × 10 = 0.0040 | 0.0001 | **≈ 0.023 USD** |
| Caché fría (primer turno del rol en 5 min) | 0.0108 escritura + 0.0018 | 0.0040 | 0.0001 | **≈ 0.017 USD** |
| Caché caliente (turnos seguidos del mismo rol) | 0.0009 lectura + 0.0014 | 0.0040 | 0.0001 | **≈ 0.006 USD** |

Las respuestas documentales agregan la revisión de citas con Haiku (< 0.001 USD). Las
preguntas de varios pasos (`plan`) hacen de 2 a 3 veces más llamadas. Con caché caliente,
**la salida pesa ~60 % del costo**, así que limitar la longitud de la respuesta ahorra
más que acortar el prompt.

**Ejemplo de escala** (ilustrativo; el TCO formal es de la Evidencia 2): 50 usuarios ×
20 preguntas al día × 22 días = 22 mil turnos al mes. A 0.006–0.023 USD por turno son
**130–510 USD al mes** en la nube.

**Costo medido.** La tabla se llena con la corrida de `make eval MODEL=cloud`: fila
"Total" del reporte en `eval/reports/` y `make operacion`.

| Conjunto | Casos | USD/consulta (media) | p50 s | p95 s |
| --- | ---: | ---: | ---: | ---: |
| Analíticas | 50 | _pendiente de corrida_ | | |
| Documentos | 20 | | | |
| Total (sin juez) | 134 | | | |

## 4. Escalado y monitoreo

**Monitoreo sin dependencias externas.** La bitácora es la fuente de verdad, porque
guarda un registro por turno con tokens, costo, modelos, latencia, decisión, veredicto
del verificador y guardrails que actuaron. `make operacion` la resume por rol. Alertas
recomendadas, con umbrales de partida:

| Señal | Umbral de alerta | Lectura |
| --- | --- | --- |
| Costo diario total | > 2× la media de 7 días | Abuso, bucle o cambio de prompt que alargó respuestas |
| Usuarios con `429 presupuesto_agotado` | > 5 % de los activos | Presupuesto mal dimensionado o uso indebido |
| Latencia p95 | > 20 s | Proveedor lento, circuito abierto o CPU saturada (reranker, DeBERTa) |
| Turnos con `cifras_sin_respaldo` o abstención | > 2 % | Regresión del modelo o del prompt; la meta de evaluación es 0 |
| Bloqueos de guardrail por usuario | > 3 en un día | Intento de inyección o falso positivo que hay que revisar |
| Circuito abierto (log `circuito … abierto`) | Cualquiera | Caída del proveedor; el perfil híbrido cae a local |

**Langfuse** (opcional, `make observabilidad`) añade la vista por traza: cada llamada al
modelo con su costo, cada herramienta con su resultado (sin los datos), los guardrails y
el veredicto del verificador. Se agrupa por usuario, por conversación y por versión de
prompt.

**Escalado.** El cuello de botella no es la base sino:

1. **El límite de tokens por minuto de la cuenta de Anthropic.** El circuit breaker y la
   cadena de destinos degradan con orden, y el límite por usuario evita que una persona
   agote la cuota de todos.
2. **La CPU de los modelos auxiliares en la API.** El reranker y el clasificador corren
   por turno. Con más de unos 20 turnos concurrentes conviene separarlos en un servicio
   de inferencia o usar GPU.

Para crecer, primero se mueven conversaciones y límites a Redis y se agregan réplicas de
la API. Después, en volúmenes altos, el perfil híbrido resuelve la clasificación en local.
