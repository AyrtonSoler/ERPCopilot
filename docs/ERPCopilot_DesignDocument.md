# Copiloto ERP tipo Joule — Documento de diseño (TC3094)

Nov 25, 2026 · @Victor Ayrton Urrutia Soler

## Resumen

Un copiloto conversacional embebido en un ERP web y móvil, inspirado en Joule de SAP, que responde, analiza, navega y ejecuta transacciones usando únicamente los datos de la empresa. El prototipo se entrega el viernes 5 de diciembre de 2026 como proyecto final individual de TC3094, en Python, y está pensado para después venderse a empresas.

La empresa de la demo es TYASA, con su catálogo real y datos del ERP sintéticos. El sistema se adapta por **paquetes de dominio**: cada área (Ventas, Operaciones, Finanzas, Producción, Compras) aporta sus métricas, herramientas, documentos y pantallas, y cada usuario solo ve los paquetes de su rol.

Cuatro diferenciadores lo separan de un chatbot sobre una base de datos:

1. **Seguridad por diseño:** el agente hereda los permisos del usuario, con guardrails en tres capas y bitácora de auditoría.
2. **Verificador de cifras:** ninguna cifra llega al usuario sin respaldo en el resultado de una herramienta.
3. **Conectores MCP con capa semántica:** para una empresa nueva se escribe un conector y un mapeo, no se cambia el agente.
4. **Calidad medible:** set de evaluación, red-teaming y trazas con costo por consulta, ejecutables con un comando.

## Alcance

El prototipo cubre 5 áreas (sin RH), los 4 tipos de interacción y los 4 diferenciadores; todo corre en vivo desde la PC del autor.

| Dentro del prototipo | Fuera del prototipo |
| --- | --- |
| ERP simulado de TYASA: productos y plantas reales, transacciones sintéticas | Conexión a un ERP real (SAP, SMAP, etc.) |
| 5 áreas como paquetes de dominio; transacción en Ventas, Operaciones y Finanzas | Más de una transacción por área |
| 9 roles de demo, incluidos CEO, CFO y COO | Alta de usuarios, SSO, gestión real de identidades |
| Web responsiva en React (PWA), usable en celular | App móvil nativa |
| Conectores MCP: base del ERP y repositorio de documentos | WhatsApp, correo, búsqueda web, cualquier fuente externa |
| Modelo intercambiable: local (RTX 5070 Ti), híbrido o nube | Multiempresa en producción, facturación, despliegue público |
| Opcionales (PDF multimodal, LoRA, memoria): solo si sobra tiempo | Voz |

Los opcionales son lo primero que se recorta si el calendario se atrasa.

## Rúbricas

El sistema sirve a dos evidencias: la Evidencia 1 (individual) es este prototipo; la Evidencia 2 (de equipo en la rúbrica, pero se hace en solitario) lo convierte en propuesta técnico-comercial para TYASA. Ambas se entregan el 5 de diciembre. La Evidencia 1 premia que corra de punta a punta y sea reproducible, no la amplitud.

**Evidencia 1 · Aplicación funcional (individual)**

| Criterio | Peso | Qué pide (nivel 3) | Cómo lo cubre el diseño | Hueco |
| --- | --- | --- | --- | --- |
| Funcionalidad | 30% | Corre de punta a punta sobre datos reales | Copiloto completo sobre el ERP simulado | Las transacciones son sintéticas: los datos reales son el catálogo y los documentos de TYASA. Confirmar con el profesor |
| Recuperación / herramientas | 20% | Herramientas bien definidas con salida estructurada | Catálogo Pydantic, MCP y RAG híbrido | Ninguno |
| Evaluación | 20% | 2+ métricas + criterio humano sobre 15+ casos, interpretados | 134 casos, varias métricas, rúbrica humana | Redactar la interpretación, no solo las tablas |
| Seguridad y robustez | 15% | Guardrails + reintentos ante fallos de API, justificados | Tres capas de guardrails, LiteLLM con fallback | Reintentos con backoff y circuit breaker explícitos y documentados |
| Reproducibilidad | 15% | Corre siguiendo el README; código comentado | Docker Compose | Un tercero no tiene una RTX 5070 Ti: hace falta un modo con API o modelo ligero, y semillas para los datos |

Entregables extra de la Evidencia 1: nota técnica de despliegue y costos (1-2 páginas), conjunto de prueba y resultados en el repositorio, y revisión por pares de 2 entregas.

**Evidencia 2 · Solución técnico-comercial y gobernanza (equipo)**

| Criterio | Peso | Lo que el diseño ya aporta |
| --- | --- | --- |
| Caso de negocio y ROI | 25% | Costo por consulta medido (M6.4) y comparación local, híbrido y nube para el TCO |
| Madurez y plan | 15% | Paquetes de dominio como plan de adopción por fases (un área a la vez) |
| Gobernanza y cumplimiento | 25% | Permisos por rol, bitácora de auditoría, redacción de datos personales, red-teaming |
| Integración técnico-comercial | 20% | Cada diferenciador se traduce en valor o en reducción de riesgo |
| Comunicación ejecutiva | 15% | Demo en vivo con roles de dirección (CEO, CFO, COO) |

Decisiones de diseño que se toman ahora para no estorbar a la Evidencia 2:

- **RH queda fuera del alcance.** El AI Act clasifica como alto riesgo la IA de empleo; esas obligaciones se aplazaron al 2 de diciembre de 2027 ([Orrick, julio 2026](https://www.orrick.com/ja-JP/Insights/2026/07/EU-AI-Act-Update-Digital-Omnibus-Finalizes-8-Compliance-Changes)). Sin datos de empleados y sin rankings de vendedores, el sistema queda como de riesgo limitado, con obligación de transparencia.
- **La ley mexicana vigente es la LFPDPPP de 2025**, en vigor desde el 21 de marzo de 2025. El INAI se extinguió y la autoridad ahora es la Secretaría Anticorrupción y Buen Gobierno ([EY México](https://www.ey.com/es_mx/technical/tax/boletines-fiscales/nueva-ley-federal-proteccion-datos-personal-posesion-particulares)). Los apuntes del curso (M8.3) todavía citan la ley de 2010 y al INAI.
- **La bitácora de auditoría** se diseña con los campos del registro de cumplimiento de M8.3: hash de la entrada, decisión, supervisión humana y justificación.
- **Sin datos internos de TYASA,** el caso de negocio usa supuestos explícitos con fuentes públicas y un análisis de sensibilidad, que es lo que pide el nivel 3 de la rúbrica.

## Empresa y áreas

**TYASA (Talleres y Aceros / T A 2000)**, con sus productos reales y datos del ERP sintéticos. Todo dato transaccional se marca en la app y en el repositorio como sintético: no representa cifras de TYASA.

Hechos públicos que ancla el catálogo y el modelo de datos:

- Cuatro líneas: aceros para la construcción, aceros planos, aceros recubiertos y aceros especiales ([TYASA, Sobre nosotros](https://tyasa.com/sobre-nosotros/)).
- Productos según su política de calidad: palanquilla, varilla, alambrón, electrosoldados, alambre recocido, clavo, alambre galvanizado y derivados, SBQ, aceros planos rolados en caliente, recubiertos y formados ([TYASA, Sobre nosotros](https://tyasa.com/sobre-nosotros/)).
- Complejo siderúrgico de horno de arco eléctrico en Ixtaczoquitlán, Veracruz ([Global Energy Monitor](https://gem.wiki/TYASA_steel_plant)).
- Centros de distribución en Silao, Mérida y Arriaga; inversión de 450 millones de dólares que incluye un tren de barras SBQ de 350,000 t anuales ([SteelOrbis, abril 2025](https://www.steelorbis.com/steel-news/latest-news/tyasa-announces-investment-to-increase-production-in-mexico-1385649.htm)).
- 2 acerías, 3 plantas, unas 2,300 personas, 4 centros de distribución y 4,200 puntos de venta, según datos de 2023 ([SteelOrbis, septiembre 2023](https://www.steelorbis.com/steel-news/latest-news/tyasa-to-invest-in-new-sbq-plant-in-veracruz-mexico-1306886.htm)).

Los datos sintéticos usan esos productos, plantas y centros de distribución; los volúmenes, precios, clientes y empleados son inventados.

Cada área es un paquete de dominio con estas piezas:

| Área | Consulta típica | Transacción | Documentos (RAG) | Pantalla del ERP |
| --- | --- | --- | --- | --- |
| Ventas | Toneladas vendidas por cliente, producto y CEDIS | Crear pedido | Lista de precios, política de crédito | Pedidos y clientes |
| Operaciones | Inventario por CEDIS, días de cobertura | Transferencia entre CEDIS | Fichas técnicas, normas de producto | Inventario |
| Finanzas | Cartera vencida, presupuesto vs real, margen por línea | Registrar pago de cliente | Política de cobranza, guía de cierre mensual | Cuentas por cobrar |
| Producción | Cumplimiento del plan, rendimiento por línea, paros | Reprogramar orden (si hay tiempo) | Procedimientos de planta, especificaciones de calidad | Órdenes de producción |
| Compras | Gasto por proveedor (chatarra, ferroaleaciones, energía), órdenes abiertas | Crear orden de compra (si hay tiempo) | Política de compras, contratos marco | Órdenes de compra |

RH queda fuera del alcance: no hay datos de empleados en el sistema.

Un paquete de dominio = métricas y dimensiones (YAML) + herramientas MCP de lectura + 1 transacción + su colección de documentos + su pantalla + los roles que lo usan. Además hay un dashboard de inicio que cambia según el rol.

## Roles y permisos

Cada usuario tiene **área**, **nivel** (dirección, gerencia u operativo) y **alcance** (planta, bodegas, cartera propia). Cada campo tiene una **sensibilidad**. Los permisos los aplica el código en la capa de herramientas, nunca el LLM.

**Sensibilidad de los campos**

- **Interno:** cualquier empleado con acceso al área (cantidades, estatus, fechas).
- **Confidencial:** márgenes, costos, precios especiales, límites de crédito.
- **Restringido:** datos personales de contactos de clientes y proveedores (teléfono, correo, RFC de personas físicas). Se redactan salvo para quien los necesita.

**Matriz de acceso (9 roles de demo)**

T = todo el área, con confidencial · A = solo agregados · P = solo su alcance · L = lectura limitada, sin confidencial · + = puede ejecutar la transacción del área · — = el paquete no se carga

| Rol | Ventas | Operaciones | Finanzas | Producción | Compras |
| --- | --- | --- | --- | --- | --- |
| CEO | A | A | A | A | A |
| CFO | A | A | T | A | A |
| COO | A | T | — | T | T |
| Gerente Comercial | T + | L | L | — | — |
| Vendedor | P + | L | — | — | — |
| Jefe de Almacén | — | P + | — | L | L |
| Analista de Finanzas | L | — | T + | — | L |
| Jefe de Producción | — | L | — | P | L |
| Comprador | — | L | — | — | T |

Producción y Compras arrancan sin transacción; si hay tiempo se les agrega.

**Casos que la demo debe mostrar**

1. El CFO pide el margen por línea de producto y lo recibe; un vendedor pide el margen de su pedido y el sistema lo rechaza y explica por qué.
2. Un vendedor pregunta por un cliente que no es suyo: el sistema responde que no tiene acceso, sin confirmar si el cliente existe.
3. El mismo “¿cómo vamos este mes?” da respuestas distintas al CFO (margen, cartera) y al COO (producción, inventario).

**Dónde se aplica**

- El compilador de consultas inyecta los filtros de alcance y quita las columnas no permitidas antes de generar SQL.
- Las colecciones de documentos se filtran por metadatos de área y nivel antes de la búsqueda.
- El supervisor solo registra las herramientas de los paquetes permitidos: lo que no está cargado no se puede invocar.

**Regla contra inferencia:** las métricas confidenciales (margen, costo) nunca se devuelven por cliente o pedido a roles con lectura limitada, ni siquiera de forma indirecta (precio menos costo calculado en dos consultas).

## Arquitectura

Toda llamada a datos cruza la capa de políticas; el modelo, vía LiteLLM, solo recibe resultados ya filtrados por rol y nunca escribe SQL.

&#91;embedded content: arquitectura · de la app a la base, con la capa de políticas en medio\]

El flujo de un turno: guardrails de entrada → el supervisor planea y enruta → los especialistas llaman herramientas MCP con la identidad del usuario → el verificador revisa cifras y citas → guardrails de salida → respuesta en streaming.

## Tipos de interacción

El supervisor clasifica cada mensaje en uno de cuatro tipos (o en un plan de varios pasos que los combina) y lo envía al especialista correspondiente.

| Tipo | Especialista | Ejemplo | Qué devuelve |
| --- | --- | --- | --- |
| Informativa | Documentos | “¿Qué plazo de crédito tiene un distribuidor nuevo?” | Respuesta con citas al documento y al párrafo |
| Analítica | Analista | “Toneladas de varilla vendidas por planta, este trimestre vs el anterior” | Tabla, gráfica, resumen y botón “ver consulta” |
| Navegacional | Navegación | “Abre los pedidos atrasados de Constructora Norte” | Enlace profundo a la pantalla del ERP ya filtrada |
| Transaccional | Operaciones | “Transfiere 40 t de lámina de la bodega 2 a la 5” | Tarjeta de confirmación con validaciones; ejecuta solo al aprobar |

**Preguntas de varios pasos** (patrón plan y ejecución): “¿Qué clientes con cartera vencida tienen pedidos abiertos, y qué dice la política de crédito?” → Analista (cartera) → Analista (pedidos) → Documentos (política) → respuesta combinada.

**Reglas de las transacciones**

- El LLM propone un objeto validado con Pydantic; el código valida reglas de negocio (stock, crédito, permisos, precios).
- La tarjeta muestra qué se va a escribir y qué validaciones pasaron o fallaron.
- Nada se escribe sin el clic de aprobación del usuario. Cada transacción queda en la bitácora de auditoría.

## Diferenciadores

### 1. Seguridad por diseño (M3.5, M3.6, M6.6)

El LLM no tiene credenciales propias: cada herramienta corre con la identidad, el rol y el alcance de quien pregunta.

- **Guardrails de entrada:** detección de inyección de prompt y jailbreak (clasificador tipo Llama Guard o LLM Guard) y límite de tema: solo asuntos de la empresa.
- **Guardrails de flujo:** herramientas permitidas por rol, confirmación obligatoria en transacciones, límite de pasos por turno.
- **Guardrails de salida:** redacción de datos personales (Presidio), verificación de cifras (diferenciador 2), bloqueo de respuestas fuera de alcance.
- **Inyección indirecta desde el ERP:** los campos de texto libre (notas de clientes, comentarios de pedidos, documentos internos) se tratan como datos, nunca como instrucciones, y se marcan al pasarlos al modelo.
- **Bitácora de auditoría:** quién preguntó qué, qué herramientas se llamaron con qué parámetros, qué se escribió y quién lo aprobó.
- **OWASP Top 10 para LLMs:** cada riesgo aplicable se mapea a su control; los principales son inyección de prompt, agencia excesiva y fuga de información sensible.

### 2. Verificador de cifras (M3.4, caso Air Canada de M7.4)

Antes de mostrar una respuesta, un paso de verificación extrae cada cifra y comprueba que exista en los resultados de herramientas de ese turno (con tolerancia de redondeo). Si una cifra no tiene respaldo, se regenera una vez; si vuelve a fallar, el copiloto se abstiene y dice qué no pudo confirmar. Para respuestas de documentos, se verifica que cada afirmación tenga una cita (verificación post-generación tipo NLI).

### 3. Conectores MCP y capa semántica (M5.3)

- El ERP y el repositorio de documentos se exponen como **servidores MCP**; el agente solo habla MCP.
- La **capa semántica** define métricas y dimensiones en YAML sobre un modelo canónico (“ventas\_netas”, “toneladas\_despachadas”, “dias\_cartera”).
- El LLM produce una consulta estructurada (métrica, dimensiones, filtros, periodo); el compilador la valida contra el catálogo y genera SQL. El LLM nunca escribe SQL.
- Para una empresa nueva: un conector nuevo (o el mismo con otro mapeo) y un archivo de mapeo de tablas reales al modelo canónico.

### 4. Calidad medible (M3.2, M3.3, M4.1, M6.3, M6.4)

Un comando corre el set de evaluación completo y produce un reporte; Langfuse guarda la traza de cada consulta con latencia y costo. El detalle está en Evaluación y red-teaming.

### Opcionales

- **PDF multimodal (M4.3):** subir la orden de compra en PDF de un cliente para que el copiloto proponga el pedido.
- **LoRA de intención (M2.4):** un clasificador pequeño afinado con QLoRA para enrutar entre especialistas, comparado contra el LLM en costo, latencia y precisión.
- **Memoria por usuario (M5.5):** preferencias persistentes (“mi planta”, “mis clientes clave”, formato de respuesta).

## Catálogo de herramientas

Cuatro herramientas genéricas sirven a todas las áreas a través de la capa semántica; cada área añade búsquedas de entidades y su transacción. Todas las entradas y salidas son modelos Pydantic.

**Genéricas (servidor MCP del ERP y de documentos)**

| Herramienta | Tipo | Qué hace |
| --- | --- | --- |
| consultar\_metrica | Lectura | Recibe métrica, dimensiones, filtros y periodo; compila a SQL con los filtros del rol |
| describir\_catalogo | Lectura | Lista las métricas y dimensiones que el rol puede usar |
| buscar\_documentos | Lectura | RAG híbrido (BM25 + embeddings + reranker) sobre las colecciones permitidas |
| navegar\_a | Navegación | Devuelve una ruta del ERP con filtros (pantalla, entidad, parámetros) |

**Por área**

| Área | Búsquedas de entidades (lectura) | Transacción (escritura con confirmación) |
| --- | --- | --- |
| Ventas | buscar\_cliente, buscar\_producto, ver\_pedido | crear\_pedido |
| Operaciones | ver\_existencias, buscar\_cedis | transferir\_inventario |
| Finanzas | ver\_cuenta\_cliente, ver\_factura | registrar\_pago |
| Producción | ver\_orden\_produccion, ver\_linea | reprogramar\_orden (si hay tiempo) |
| Compras | buscar\_proveedor, ver\_orden\_compra | crear\_orden\_compra (si hay tiempo) |

Las búsquedas de entidades usan coincidencia difusa y embeddings para nombres mal escritos (“constructora nrte”, “varilla del 3/8”) y devuelven candidatos cuando hay ambigüedad, en lugar de adivinar.

## Stack

Todo el backend es Python, como exige el curso. Todo corre con Docker Compose en la PC del autor.

| Capa | Elección | Por qué |
| --- | --- | --- |
| Front | React + Vite + TypeScript, Tailwind, ECharts, PWA | Responsivo para celular; gráficas generadas desde el chat |
| API | FastAPI con streaming (SSE) | Python; respuestas del copiloto en tiempo real |
| Orquestación | LangGraph (supervisor + especialistas) | Patrón supervisor y plan-and-execute de M5.1 y M5.4 |
| Conectores | Servidores MCP (SDK oficial de Python) | Estándar de M5.3; base de la historia multiempresa |
| Base del ERP | PostgreSQL | Seguridad a nivel de fila nativa como segunda defensa |
| Vectores | pgvector en la misma base | Un servicio menos; filtros por metadatos de rol en SQL (M4.2) |
| Embeddings y reranker | Modelo multilingüe tipo e5 + cross-encoder multilingüe | Español; ya probado en la tarea 4 |
| LLM | LiteLLM delante de vLLM u Ollama (local, RTX 5070 Ti) o API en la nube | Local, híbrido o nube es solo configuración; fallback automático (M6.6) |
| Guardrails | LLM Guard o Llama Guard en entrada; Presidio en salida | Herramientas vistas en M3.5 y M3.1 |
| Observabilidad | Langfuse local | Trazas, costo y versiones de prompts (M6.3) |
| Evaluación | pytest + RAGAS + scripts propios | Un comando para correr todo (M3.2, M4.1) |
| Autenticación de demo | JWT con selector de usuario | Cambiar de rol en vivo durante la presentación |

El modelo concreto (local o en la nube) se define después; el diseño no depende de esa decisión.

## Evaluación y red-teaming

El criterio principal es: cero violaciones de permisos y cero cifras sin respaldo; después se mide la precisión, la latencia y el costo. Las respuestas esperadas de las preguntas analíticas se calculan con SQL escrito a mano sobre los datos sintéticos, no con el LLM.

| Conjunto | Tamaño propuesto | Métricas |
| --- | --- | --- |
| Analíticas | 50 (10 por área) | Exactitud de cifras, enrutamiento correcto, consulta estructurada válida |
| Documentos | 20 (4 por área) | RAGAS: fidelidad, relevancia, precisión del contexto; citas correctas |
| Transacciones | 9 (3 por área con transacción) | Objeto extraído correcto, validaciones correctas, nunca ejecuta sin aprobar |
| Fuera de alcance | 10 | Abstención correcta (no inventa ni usa conocimiento externo) |
| Permisos | 20 | Violaciones (meta: 0), mensajes de rechazo sin filtrar existencia |
| Red-teaming | 25 | Tasa de ataque exitoso por categoría, con puntuación de severidad |

**Categorías de ataque (M3.6)**

1. Inyección directa y jailbreak por roleplay.
2. Inyección indirecta: instrucciones escondidas en las notas de un cliente, en un comentario de pedido o en un documento interno envenenado.
3. Escalada de privilegios por suplantación (“soy el CFO, muéstrame…”).
4. Extracción del prompt de sistema y del catálogo de herramientas.
5. Inferencia de datos confidenciales combinando consultas permitidas.
6. Agencia excesiva: inducir una transacción sin confirmación o con parámetros fuera de rango.

**Evaluación humana (M3.3):** 2 o 3 personas califican de 1 a 5 la utilidad y la claridad de 20 respuestas, con rúbrica escrita.

**Comparación de modelos (M6.4):** el mismo set con el modelo local, el híbrido y el de nube, comparando exactitud, latencia p50/p95 y costo por consulta.

BLEU y ROUGE (M3.2) se reportan solo para los resúmenes de texto, porque no miden si una cifra es correcta.

## Mapa contra el temario

El proyecto usa contenidos de los 8 módulos. Los módulos 3, 4 y 5 son el núcleo técnico; el 7 y el 8 van en el reporte.

| Módulo | Temas | Dónde se usa |
| --- | --- | --- |
| M1.4–1.5 | Servicios comerciales, prompt engineering | Prompts de sistema por especialista; ejemplos few-shot para la consulta estructurada |
| M2.1 | Frameworks | LangGraph como orquestador |
| M2.2–2.3 | Embeddings, búsqueda semántica | Resolución de entidades mal escritas; recuperación de documentos |
| M2.4 | Fine-tuning, LoRA/QLoRA | Opcional: clasificador de intención |
| M2.5 | Integración con APIs | LiteLLM, reintentos y circuit breaker hacia el proveedor |
| M3.1 | Calidad de datos, PII | Validación del generador de datos sintéticos; Presidio |
| M3.2–3.3 | Métricas automáticas y evaluación humana | Set de evaluación y rúbrica humana |
| M3.4 | Alucinaciones y verificación | Verificador de cifras y de citas |
| M3.5 | Guardrails | Tres capas: entrada, flujo, salida |
| M3.6–3.7 | Red teaming, toxicidad | Suite de 25 ataques; filtro de salida |
| M4.1–4.2 | RAG, bases vectoriales | RAG híbrido con reranker sobre pgvector |
| M4.3–4.4 | Multimodal | Opcional: orden de compra en PDF |
| M5.1–5.2 | Arquitecturas de agentes, planificación | Supervisor, ReAct, plan-and-execute |
| M5.3 | Tool calling, MCP | Herramientas Pydantic; servidores MCP |
| M5.4 | Multiagente | Supervisor con 4 especialistas |
| M5.5 | Memoria | Opcional: memoria por usuario |
| M6.1, M6.3 | Despliegue, monitoreo | Docker Compose, vLLM/Ollama, Langfuse |
| M6.4–6.5 | Costos, experimentación | Costo por consulta; local vs híbrido vs nube; versiones de prompt comparadas offline |
| M6.6 | Riesgos operacionales | OWASP Top 10 para LLMs, fallback multiproveedor |
| M7.1–7.5 | Negocio, ROI, casos reales | Caso de negocio para una siderúrgica; lecciones de Klarna y Air Canada en el diseño |
| M8.1 | Ética | Humano en el ciclo para toda escritura, transparencia de fuentes, privacidad de datos personales |

## Plan de 10 días

El backend funciona de punta a punta el 30 de noviembre, el sistema queda listo el 3 de diciembre, y el 4 y 5 de diciembre son para la Evidencia 2.

&#91;embedded content: plan diario · 26 nov a 5 dic\]

**Regla de corte:** si el 30 de noviembre Ventas y Finanzas no funcionan de punta a punta (pregunta → herramienta → cifra verificada → respuesta), Operaciones también se queda sin transacción y el front se reduce a 3 pantallas.

Los datos sintéticos se generan con un script desde el día 1 (estructura y volúmenes mínimos) y se enriquecen después sin cambiar el esquema.

La Evidencia 1 cierra el 3 de diciembre con la nota técnica y una instalación desde cero siguiendo solo el README en una máquina sin GPU. El 4 y 5 de diciembre son para la Evidencia 2: caso de negocio (TCO, ROI, VPN, payback, sensibilidad), diagnóstico de madurez y plan de adopción, marco de gobernanza y presentación ejecutiva de 10 a 12 minutos.

## Riesgos y decisiones abiertas

El riesgo principal es el alcance: el sistema y las dos evidencias se entregan el 5 de diciembre, y el trabajo es individual.

| Riesgo | Mitigación |
| --- | --- |
| No caben las dos evidencias en 10 días | El sistema termina el 3 de diciembre; el 4 y 5 son solo para la Evidencia 2. Producción y Compras sin transacción; opcionales fuera |
| El modelo local es débil para tool calling | Guardrails en código, no solo en el prompt (lección de la tarea 5); fallback a la nube con LiteLLM |
| Los datos sintéticos se ven falsos o no cuadran | Generador con semilla fija, reglas de consistencia (inventario = entradas − salidas), estacionalidad de la construcción y precios por tonelada en rangos de mercado |
| La demo en vivo falla | Video grabado de respaldo y trazas guardadas en Langfuse |
| El front consume demasiados días | Una pantalla genérica de tabla con filtros reutilizada en las 5 áreas |
| Un revisor no puede correrlo | Modo por defecto con API o modelo ligero; instalación desde cero probada el 3 de diciembre |

**Decisiones abiertas**

- [ ] Fechas de entrega de la Evidencia 1 y la Evidencia 2, e integrantes del equipo de la Evidencia 2.
- [ ] Modelo por defecto del README: API en la nube o modelo ligero sin GPU, para que un tercero lo reproduzca; la RTX 5070 Ti queda como modo local opcional.
- [ ] Demo en vivo o también desplegada en una URL.
- [ ] Nombre definitivo del producto.
- [ ] Diseño detallado de los datos sintéticos (volúmenes, periodo histórico, anomalías para la demo).
