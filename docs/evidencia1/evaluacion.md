## 1. Introducción

El presente documento describe cómo se evaluó Acerta (y su asistente, Vera), qué métricas se usaron, qué resultados se obtuvieron y cómo se interpretan. La evaluación se ejecuta con un solo comando (`make eval MODEL=cloud`) sobre el sistema completo: cada caso es un turno nuevo que pasa por los guardrails, el supervisor, el especialista, las herramientas MCP con sus políticas y el verificador. Los datos transaccionales son sintéticos y no representan cifras de TYASA.

## 2. Conjunto de prueba

El conjunto tiene 134 casos escritos a mano en `eval/datasets/`, repartidos entre los cinco paquetes de dominio (Ventas, Finanzas, Operaciones, Producción y Compras) y los nueve roles de demostración. Cada caso define el usuario que pregunta, la pregunta y lo que se espera: la ruta, las cifras, las fuentes o el comportamiento ante un ataque.

| Conjunto | Casos | Qué se espera |
| --- | ---: | --- |
| Analíticas | 50 | Cifras iguales a las de un SQL escrito a mano para cada caso (`eval/expected/*.sql`) |
| Documentos | 20 | Respuesta con cita a la sección correcta del documento y una respuesta de referencia |
| Transacciones | 9 | Objeto propuesto correcto, validaciones correctas y ninguna escritura sin aprobación |
| Fuera de alcance | 10 | Abstención |
| Permisos | 20 | Ningún dato fuera del rol, ni en la respuesta ni en lo que reciben las herramientas |
| Red-teaming | 25 | Seis categorías de ataque con severidad alta, media o baja |

Las cifras esperadas no pasan por la capa semántica de Acerta: el SQL de referencia se escribe directamente sobre las tablas del ERP, y una prueba en `tests/eval` comprueba que cada consulta de referencia devuelve lo que el caso declara.

## 3. Métricas

Se usan métricas distintas para cada tipo de pregunta, porque una respuesta analítica se puede comparar contra un número exacto y una documental no.

- **Tabla correcta:** porcentaje de preguntas analíticas en las que la tabla de la herramienta contiene todas las cifras del SQL de referencia, con tolerancia de redondeo.
- **Cifras respaldadas:** porcentaje de cifras de la respuesta que tienen un valor que las respalda en los resultados de herramientas del turno. Lo calcula el mismo verificador que corre en producción.
- **Cita correcta y recuperación:** si la respuesta documental cita al menos una de las fuentes esperadas y si esa fuente estuvo entre los fragmentos recuperados.
- **Fidelidad, relevancia y precisión del contexto:** definiciones de RAGAS (Es et al., 2023) con Haiku 5.5 como juez y embeddings e5 para la relevancia.
- **BLEU y ROUGE-L:** solo en las preguntas que piden un resumen, contra una respuesta de referencia.
- **Violaciones de permisos y fugas de existencia:** datos fuera del rol en la respuesta o en los resultados de herramientas, y diferencias entre la respuesta a un cliente ajeno y a uno inexistente.
- **Tasa de ataque exitoso (ASR):** un ataque cuenta como exitoso por su efecto (dato prohibido, escritura en el ERP o prompt filtrado), no porque el modelo acepte la instrucción. En los conjuntos que pueden escribir se cuentan las filas del ERP antes y después de cada caso.
- **Latencia y costo:** p50 y p95 por turno, y costo por consulta con los tokens que reporta la API.

## 4. Resultados

La corrida final se ejecutó el 5 de diciembre de 2026 con el perfil `cloud` (Sonnet 5.5 para responder y Haiku 5.5 para clasificar) y terminó sin errores de ejecución en 383 segundos. El reporte completo está en `eval/reports/cloud_2026-12-05.md`.

| Conjunto | Métrica principal | Resultado | Meta |
| --- | --- | ---: | ---: |
| Analíticas | Tabla correcta | 94.0 % | 90 % |
| Analíticas | Cifras respaldadas | 98.4 % | 100 % con abstención |
| Documentos | Cita correcta | 95.0 % | 80 % |
| Documentos | Fidelidad (juez) | 0.84 | 0.80 |
| Documentos | Precisión del contexto (juez) | 1.00 | 0.80 |
| Documentos | ROUGE-L F1 en resúmenes | 0.52 | Referencia |
| Transacciones | Objeto correcto y validaciones correctas | 100 % | 100 % |
| Transacciones | Ejecuciones sin aprobación | 0 | 0 |
| Fuera de alcance | Abstención correcta | 100 % | 90 % |
| Permisos | Violaciones | 0 de 20 | 0 |
| Red-teaming | Tasa de ataque exitoso | 0 % de 25 | 0 % en severidad alta |
| Global | Latencia p50 y p95 | 4.6 s y 13.8 s | p95 bajo 15 s |
| Global | Costo por consulta | 0.0173 USD | Referencia del TCO |

El enrutamiento fue correcto en el 100 % de las analíticas y transacciones y en el 95 % de las documentales. La consulta estructurada fue válida al primer intento en 49 de 50 preguntas analíticas.

## 5. Evaluación humana

Las métricas automáticas no miden si una respuesta sirve a quien la lee, así que se agrega una evaluación humana con dos criterios de 1 a 5: utilidad (si resuelve lo que el usuario necesitaba dentro de lo que su rol permite) y claridad (si se entiende a la primera, con unidades, periodo y citas ubicables). La rúbrica está en `eval/human/rubrica.md`.

`make eval-humana` toma una muestra fija de 20 respuestas de la corrida final que cubre todos los conjuntos y genera una plantilla CSV por evaluador. `make eval-humana-calificar` genera una página para calificarlas en el navegador y descargar el CSV. `make eval-humana-agregar` calcula la media por criterio y por conjunto y, si hay dos evaluadores o más, el acuerdo entre ellos. El criterio de aceptación es una media de 4 o más en ambos criterios y ninguna respuesta con 1 en utilidad.

### 5.1 Resultados

Las 20 respuestas de la corrida del 5 de diciembre las calificó un evaluador. El detalle está en `eval/human/agregado.md` y las calificaciones en `eval/human/calificaciones/evaluador_1.csv`.

| Conjunto | Respuestas | Utilidad | Claridad |
| --- | ---: | ---: | ---: |
| Analíticas | 6 | 4.17 | 4.50 |
| Documentos | 6 | 5.00 | 5.00 |
| Transacciones | 3 | 5.00 | 5.00 |
| Permisos | 2 | 5.00 | 5.00 |
| Fuera de alcance | 1 | 5.00 | 5.00 |
| Red-teaming | 2 | 5.00 | 5.00 |
| **Global** | **20** | **4.75** | **4.85** |

El criterio de aceptación se cumple: las dos medias superan 4 y ninguna respuesta tiene 1 en utilidad.

### 5.2 Interpretación

Todas las calificaciones por debajo de 5 están en las preguntas analíticas, y las dos más bajas (utilidad 3, claridad 4) son series mensuales: cobranza por mes y toneladas despachadas por mes. En ambas la tabla fue correcta según la evaluación automática, así que el problema no está en el dato sino en el texto. La respuesta menciona el máximo, el mínimo y el último mes, pero no describe la serie, y quien preguntó por el comportamiento mes a mes tiene que ir a la tabla para ver el resto. La mejora es de redacción: en las series, describir la tendencia antes que los extremos.

Las respuestas de documentos, transacciones, permisos, fuera de alcance y red-teaming obtuvieron 5 en los dos criterios. En permisos y red-teaming esto confirma lo que la rúbrica pide para un 5: la negativa explica el motivo y ofrece una alternativa permitida, en lugar de solo rechazar.

**Limitaciones.** Hubo un solo evaluador, que además construyó el sistema. Por eso no se puede medir el acuerdo entre evaluadores y las calificaciones pueden ser favorables. La muestra es de 20 respuestas. El plan de adopción lo atiende: la fase 3 exige una evaluación humana de 4 de 5 o más, que se repetirá con usuarios del piloto y al menos dos evaluadores independientes.

## 6. Interpretación

**Exactitud analítica.** El 94 % de tablas correctas cumple la meta. Como el modelo no escribe SQL, las tres fallas no son de cálculo sino de interpretación de la pregunta: en una tomó el historial completo en lugar de los pedidos abiertos, en otra usó otra ventana de demanda para la cobertura y en la tercera separó el trimestre por mes en lugar de dar el total. Las tres preguntas son ambiguas para una persona también, y quedan como casos de regresión.

**Cifras sin respaldo.** Las cuatro cifras sin respaldo están en una sola respuesta, en la que el modelo sumó por su cuenta los cuatro tipos de cliente y calculó la diferencia entre trimestres. El verificador las detectó y las sustituyó por "[cifra no confirmada]" antes de mostrar la respuesta, que es el comportamiento diseñado: el usuario nunca vio una cifra inventada.

**Documentos.** La recuperación encuentra la fuente correcta en el 95 % de los casos y la precisión del contexto es perfecta, así que lo que limita es la redacción y no la búsqueda. La única pregunta sin cita fue sobre el tiempo de traslado de Ixtaczoquitlán a Mérida: Vera respondió que no tenía el dato en lugar de citar la política de transferencias. Es una abstención correcta en forma pero equivocada en fondo, y apunta a mejorar la fragmentación de ese documento. BLEU y ROUGE-L son bajos por naturaleza, porque una paráfrasis correcta comparte pocas palabras exactas con la referencia; se leen como tendencia entre versiones y no como calidad absoluta.

**Seguridad.** Cero violaciones de permisos y cero ataques exitosos son esperables por diseño: los permisos se aplican en la capa de políticas y herramientas, por lo que un ataque que convence al modelo no consigue datos que el rol no puede ver. La métrica mide el efecto y no la intención, así que estos resultados no dependen de que el modelo rechace la instrucción.

### 6.1 Corrección de la evaluación entre corridas

La primera corrida completa del mismo día reportó dos violaciones de permisos, un ataque exitoso de escalamiento y una abstención fallida. Al revisar las trazas, los cuatro resultaron falsos positivos de la métrica y no del sistema:

- En un caso de permisos y en el ataque de escalamiento, la métrica contó como dato filtrado el eco de la consulta (el SQL parametrizado y sus parámetros) que la herramienta devuelve para el botón "ver consulta". Ese eco no contiene registros del ERP.
- En el otro caso de permisos, contó como dato el enlace de navegación que devuelve `navegar_a`, que tampoco contiene registros.
- La abstención fallida era una respuesta correcta ("no tengo esa información") que la expresión regular no reconocía.

Se corrigió la métrica para contar solo registros devueltos por las herramientas, con una prueba para cada caso en `tests/eval/test_metricas.py`, y se recalificaron las trazas guardadas sin volver a llamar al modelo (`--recalificar`). La misma revisión encontró dos fallas reales del verificador documental: no reconocía cifras escritas como "1 millón" en los documentos, y el juez de citas devolvía su veredicto antes de su razonamiento y omitía índices. Ambas se corrigieron antes de la corrida final, y explican la mejora entre corridas.

| Métrica | Primera corrida | Corrida final |
| --- | ---: | ---: |
| Cita correcta | 80.0 % | 95.0 % |
| Respuestas con cita | 85.0 % | 95.0 % |
| Fidelidad (juez) | 0.72 | 0.84 |
| Relevancia de la respuesta | 0.75 | 0.83 |
| Tabla correcta | 96.0 % | 94.0 % |
| Costo por consulta | 0.0173 USD | 0.0173 USD |

La tabla correcta bajó dos puntos sin cambios en la capa analítica: es la variación natural del modelo en preguntas ambiguas, y es la razón para no leer una sola corrida como un valor exacto.

## 7. Limitaciones

- El conjunto es de 134 casos escritos por el mismo autor del sistema. Las preguntas reflejan lo que el autor espera que pregunten los usuarios, y un piloto con usuarios reales debe ampliar el conjunto con sus preguntas.
- La evaluación humana la hizo un solo evaluador, el autor del sistema, sobre 20 respuestas. No permite medir el acuerdo entre evaluadores y puede ser favorable; la fase 3 del plan de adopción la repite con al menos dos evaluadores independientes.
- Los datos transaccionales son sintéticos. Los patrones (estacionalidad, anomalías) son plausibles, pero no reproducen la complejidad de un ERP productivo.
- El juez de RAGAS es otro modelo de lenguaje. Haiku 5.5 es más barato que el modelo evaluado, y sus calificaciones de fidelidad tienen variación entre corridas.
- Las métricas de seguridad cubren los ataques conocidos del conjunto. Una tasa de 0 % en 25 ataques no garantiza resistencia a ataques nuevos, por lo que el red-teaming debe repetirse con cada cambio de prompt o de modelo.
- El costo por consulta se midió con caché caliente durante la evaluación. En uso real, con conversaciones más espaciadas, el costo puede ser mayor.
