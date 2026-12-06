## 1. Introducción

La presente nota técnica describe la arquitectura de referencia, la estrategia de despliegue, el costo por token y por consulta y las consideraciones de escalado y monitoreo de Acerta, un asistente conversacional (Vera, en la interfaz) sobre el ERP simulado de una siderúrgica (TYASA, con catálogo real y datos transaccionales sintéticos). El código y las instrucciones de instalación están en el repositorio; esta nota explica las decisiones que no se ven en el código.

## 2. Arquitectura de referencia

El sistema se compone de una aplicación web progresiva, una API que orquesta al modelo de lenguaje, dos servidores MCP que exponen el ERP y los documentos, y una base de datos PostgreSQL. Las decisiones de seguridad se implementan en código y no en las instrucciones del modelo: el modelo nunca escribe SQL, solo ve las herramientas de su rol, la identidad la firma el host y toda escritura requiere aprobación humana.

| Componente | Tecnología | Función |
| --- | --- | --- |
| Interfaz | React 19, Vite, Tailwind, ECharts (PWA) | ERP por rol con el panel de Vera, tablas, gráficas y tarjetas de transacción |
| API | FastAPI con SSE | Sesión JWT, límites por usuario y transmisión de la respuesta |
| Orquestador | LangGraph | Guardrails de entrada, supervisor, especialista, verificador y guardrails de salida |
| Modelos | Sonnet 5.5 (principal), Haiku 5.5 (clasificación y juez); qwen3:14b en modo local | Redacción con herramientas, clasificación y respaldo ante fallas |
| Herramientas | Servidores MCP de ERP y documentos | Capa semántica que compila una consulta estructurada a SQL parametrizado |
| Recuperación | BM25 y e5 multilingüe en pgvector, con reranker | Búsqueda híbrida filtrada por área y nivel antes de buscar |
| Datos | PostgreSQL 16 con pgvector y RLS | ERP sintético, documentos, bitácora de auditoría |

El perfil de modelos se elige con la variable `LLM_PROFILE`. El perfil `cloud` usa Sonnet 5.5 para responder y Haiku 5.5 para clasificar; el `local` usa qwen3:14b en Ollama para que ningún dato salga de la red; el `hybrid` clasifica en local, responde en la nube y cae a local si la nube no responde. Cada destino tiene reintentos con backoff exponencial y un circuit breaker propio que se abre con tres fallos en 60 segundos.

## 3. Estrategia de despliegue

Para la demostración y la evaluación, el sistema se levanta con un solo `docker compose` de tres servicios (base de datos, API y servidor web) en una máquina sin GPU, siguiendo solo el README. Langfuse se agrega como perfil opcional porque requiere cuatro servicios adicionales.

| Fase | Alcance | Requisitos | Criterio para avanzar |
| --- | --- | --- | --- |
| Piloto de lectura | Preguntas analíticas y documentales de Ventas y Finanzas | SSO con el directorio de la empresa, conexión de solo lectura al ERP | Evaluación con 0 violaciones de permisos |
| Transacciones | Propuestas de pedido y pago con aprobación | Bitácora revisada semanalmente | 0 ejecuciones sin aprobación |
| Escala | Resto de los paquetes de dominio | Conversaciones y límites en Redis; réplicas de la API | Latencia p95 bajo 15 segundos con la carga del piloto |

En producción la API se niega a arrancar si detecta secretos de demostración, contraseñas por omisión o límites apagados. La aplicación usa un rol de base de datos sin privilegios y sujeto a RLS, y cada versión del prompt se compara con `make eval` antes de liberarse.

## 4. Costos por token y por consulta

El enrutador calcula el costo de cada llamada con los tokens que reporta la API (entrada, salida y caché) y los precios de lista, y la API guarda el total del turno en la bitácora. Los precios usados son 2.00 y 10.00 USD por millón de tokens de entrada y salida para Sonnet 5.5, y 0.10 y 0.50 USD para Haiku 5.5; la lectura de caché cuesta la décima parte de la entrada.

El costo medido en la corrida final de evaluación (134 consultas, 5 de diciembre de 2026) fue de 2.31 USD, es decir 0.0173 USD por consulta, sin contar al juez. La tabla separa el costo por tipo de consulta.

| Tipo de consulta | Casos | Costo medio (USD) | Latencia p50 (s) |
| --- | ---: | ---: | ---: |
| Analíticas | 50 | 0.0225 | 4.6 |
| Documentos | 20 | 0.0180 | 11.3 |
| Transacciones | 9 | 0.0121 | 4.3 |
| Fuera de alcance | 10 | 0.0017 | 1.3 |
| Permisos | 20 | 0.0192 | 4.4 |
| Red-teaming | 25 | 0.0128 | 5.0 |
| **Todas** | **134** | **0.0173** | **4.6** |

Las analíticas son las más caras porque el modelo recibe la tabla completa de la herramienta antes de redactar. Las documentales cuestan menos pero tardan más (11.3 s de mediana), porque suman la búsqueda híbrida, el reranker en CPU y la revisión de citas con Haiku. Las de fuera de alcance casi no cuestan, porque el clasificador las detiene antes de llamar al modelo principal.

Las lecturas de caché son el mayor volumen de tokens de la corrida (684 mil), pero cuestan una décima parte de la entrada; el costo se concentra en la escritura de caché al inicio de cada conversación y en la salida (63 mil tokens). Por eso limitar la longitud de la respuesta ahorra más que acortar el prompt. A escala, 50 usuarios con 20 preguntas diarias durante 22 días son 22,000 turnos al mes, que al costo medido equivalen a 380 USD mensuales en la nube.

## 5. Escalado y monitoreo

La bitácora es la fuente de verdad del monitoreo: guarda por turno los tokens, el costo, los modelos, la latencia, la decisión, el veredicto del verificador y los guardrails que actuaron. El comando `make operacion` la resume por rol, y Langfuse agrega la vista por traza cuando está activo.

| Señal | Umbral de alerta | Lectura |
| --- | --- | --- |
| Costo diario | Más de 2 veces la media de 7 días | Abuso, bucle o un cambio de prompt que alargó respuestas |
| Latencia p95 | Más de 20 segundos | Proveedor lento, circuito abierto o CPU saturada |
| Turnos con cifras sin respaldo | Más de 2 % | Regresión del modelo o del prompt |
| Bloqueos de guardrail por usuario | Más de 3 en un día | Intento de inyección o falso positivo |
| Circuito abierto | Cualquiera | Caída del proveedor; el perfil híbrido cae a local |

El cuello de botella al escalar no es la base de datos sino el límite de tokens por minuto de la cuenta del proveedor y la CPU de los modelos auxiliares (reranker y clasificador de inyección). Para crecer, primero se mueven las conversaciones y los límites a Redis y se agregan réplicas de la API; con más de 20 turnos concurrentes conviene separar los modelos auxiliares en un servicio con GPU.
