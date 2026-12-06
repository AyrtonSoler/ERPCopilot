## 1. Resumen ejecutivo

Se recomienda aprobar un piloto de Acerta en Ventas y Finanzas con despliegue en la nube. En el escenario base, la inversión de 2.93 millones de pesos se recupera en 19 meses y genera un valor presente neto de 2.95 millones de pesos a tres años, con un retorno acumulado de 73 %. El valor no proviene principalmente de las horas que ahorra el personal, sino de la disciplina de crédito y cobranza: Vera, la asistente de Acerta, valida el saldo vencido y el límite de crédito en cada pedido que propone y pone la cartera vencida al alcance de vendedores y directores en una pregunta. Basta con que los días de cartera bajen 0.27 días para que el proyecto no pierda dinero; el escenario base supone medio día.

El riesgo principal es que ese efecto en la cartera no se materialice. Sin él, el ahorro de tiempo no paga la inversión en tres años (VPN de −3.43 millones de pesos). Por eso el piloto se diseña para medir los días de cartera desde el primer mes y el plan de adopción condiciona la segunda fase a ese indicador.

## 2. Oportunidad y organización objetivo

TYASA (Talleres y Aceros) es una siderúrgica mexicana con complejo de horno de arco eléctrico en Ixtaczoquitlán, Veracruz, cuatro líneas de producto (aceros para la construcción, planos, recubiertos y especiales) y una capacidad de 1.6 millones de toneladas anuales tras el arranque de su planta de aceros especiales en 2026 (México Industry, junio 2026). Emplea a más de 3,000 personas y distribuye desde centros como Silao, Mérida y Arriaga.

En una empresa de este tamaño, la información para decidir está en el ERP, pero llegar a ella exige reportes que prepara otra área, pantallas con muchos filtros o solicitudes a analistas. Un vendedor que quiere saber si un cliente tiene saldo vencido antes de levantar un pedido, o un director que pregunta "¿cómo vamos este mes?", depende de que alguien prepare la cifra. La investigación de McKinsey sobre trabajadores del conocimiento estimó que alrededor del 19 % de la semana laboral (unas 7.5 horas) se dedica a buscar y reunir información que ya existe en la organización.

Acerta es un asistente dentro del ERP; en la interfaz se llama Vera. Responde esas preguntas en lenguaje natural, con las cifras del ERP, respetando los permisos de cada rol, y propone transacciones que una persona aprueba. La demostración usa el catálogo real de productos y plantas de TYASA con datos transaccionales sintéticos; las cifras de este documento son supuestos explícitos y no datos de la empresa.

## 3. Solución propuesta

La solución es un asistente integrado en el ERP con cuatro tipos de interacción: preguntas analíticas (cifras, comparaciones y tendencias), preguntas informativas sobre políticas y fichas técnicas con cita al documento, navegación a pantallas filtradas, y propuestas de pedidos, pagos y transferencias. Se organiza por paquetes de dominio (Ventas, Operaciones, Finanzas, Producción y Compras), de modo que cada área se activa por separado.

| Componente | Función | Relación con el caso de negocio |
| --- | --- | --- |
| Capa semántica | Convierte la pregunta en una consulta estructurada que el código valida y compila; el modelo nunca escribe SQL | Cifras correctas sin depender de un analista |
| Políticas por rol | Aplican el acceso de cada rol antes de que el modelo vea datos | Permite abrir el sistema a 150 personas sin riesgo de fuga |
| Verificador de cifras | Compara cada cifra de la respuesta con los datos consultados | Confianza para usar la cifra en una decisión |
| Transacciones con aprobación | Validan crédito, existencias y precios antes de proponer | Disciplina de crédito: el origen del beneficio en cartera |
| Bitácora de auditoría | Registra quién preguntó, qué herramientas se usaron y quién aprobó | Cumplimiento y medición del uso real |

## 4. Supuestos del modelo financiero

Todos los cálculos están en `docs/evidencia2/caso_negocio.py`, que se ejecuta con `uv run python docs/evidencia2/caso_negocio.py` y produce las tablas de este documento. Cada supuesto lleva su fuente; los que no tienen fuente pública se marcan como supuesto y se someten al análisis de sensibilidad de la sección 8.

| Supuesto | Valor base | Fuente o razonamiento |
| --- | --- | --- |
| Ventas anuales | 23,800 millones de pesos | 1.4 Mt vendidas (88 % de la capacidad) × 17,000 MXN/t. TYASA no publica sus ventas |
| Usuarios habilitados por año | 60, 120 y 150 | Plan de adopción por fases (sección 10), cerca del 5 % de la plantilla |
| Adopción | 60 % de usuarios activos | Supuesto |
| Horas ahorradas por semana | 1.5 a 3 según el rol | Fracción de las 7.5 horas semanales de búsqueda de información (McKinsey Global Institute, 2012) |
| Costo por hora cargado | 200 a 1,200 MXN según el rol | Sueldo de referencia × 1.35 de carga social / 176 h (DataMéxico, 2026-T1, como piso) |
| Captura del tiempo liberado | 50 % | Supuesto conservador: solo la mitad del tiempo se convierte en trabajo de valor |
| Reducción de días de cartera (DSO) | 0.5 días | Supuesto; el efecto completo llega en el año 2 |
| Tasa de financiamiento | 10 % | Tasa objetivo de Banxico 6.25 % (noviembre 2026) más un diferencial corporativo |
| Tasa de descuento | 12 % | Costo de capital supuesto para una industrial mexicana |
| Costo por consulta | 0.0173 USD | Medido en la evaluación del sistema (corrida completa del 5 de diciembre de 2026, 134 casos) |
| Consultas por usuario activo | 12 al día, 230 días al año | Supuesto |
| Tipo de cambio | 18.5 MXN/USD | Supuesto de planeación |

La liberación de efectivo de una sola vez que produce la reducción de cartera no se cuenta como beneficio; solo se cuenta el costo financiero que deja de pagarse cada año. Es la lectura conservadora: incluir la liberación de caja multiplicaría el VPN.

## 5. Costo total de propiedad

La inversión inicial cubre la integración con el ERP productivo, que es el trabajo que la demostración no resuelve, más la gobernanza y la capacitación. La operación anual incluye el mantenimiento del sistema, la evaluación continua y la infraestructura.

| Concepto | Monto (MXN) |
| --- | ---: |
| Equipo de desarrollo (3 personas × 4 meses) | 1,200,000 |
| Integración con el ERP productivo (consultoría SAP) | 600,000 |
| Pruebas de seguridad y red-teaming externo | 250,000 |
| Capacitación y gestión del cambio | 300,000 |
| Gobernanza, aviso de privacidad y revisión legal | 200,000 |
| Contingencia (15 %) | 382,500 |
| **Inversión inicial (nube)** | **2,932,500** |
| Ingeniería de mantenimiento (0.5 FTE, anual) | 600,000 |
| Responsable de datos y gobernanza (0.2 FTE, anual) | 192,000 |
| Evaluación continua y red-teaming (anual) | 100,000 |

### 5.1 Comparación de opciones de despliegue

El sistema funciona con tres perfiles de modelo configurables: nube (Sonnet 5.5 y Haiku 5.5 por API), local (un modelo abierto en servidores propios) e híbrido (clasificación local y respuesta en la nube). La comparación a tres años es la siguiente, en millones de pesos.

| Opción | Inversión | Operación 3 años | TCO | VPN | Nota |
| --- | ---: | ---: | ---: | ---: | --- |
| Nube | 2.93 | 3.45 | 6.38 | 2.95 | Sonnet 5.5 y Haiku 5.5 vía API; calidad medida en la evaluación. |
| Híbrido | 3.00 | 3.85 | 6.84 | 2.57 | Clasificación local, respuesta en la nube con respaldo local. |
| Local | 3.71 | 4.16 | 7.87 | 1.60 | Modelo abierto en sitio; calidad por validar con make eval MODEL=local. |

La nube es la opción más barata porque, al volumen esperado, el costo de inferencia es pequeño frente al costo fijo de operar GPU propias: 7,552 consultas diarias serían necesarias para que la opción local igualara a la nube, contra 1,080 diarias en el año 3. La opción local se justifica solo por una razón de soberanía de datos, no de costo, y su calidad debe medirse con la misma evaluación (`make eval MODEL=local`) antes de elegirla. El modo híbrido se mantiene como respaldo ante caídas del proveedor.

## 6. Beneficios

Se cuantifican dos beneficios. El primero es la productividad: horas que el personal deja de dedicar a buscar o pedir información, valoradas a su costo cargado y descontadas por adopción y captura. El segundo es el capital de trabajo: el costo financiero que se evita al reducir los días de cartera, porque Vera valida el saldo vencido al proponer cada pedido y facilita el seguimiento de cobranza.

| Grupo de rol | Usuarios (año 3) | Costo hora (MXN) | Horas ahorradas por semana |
| --- | ---: | ---: | ---: |
| Dirección | 8 | 1,200 | 1.5 |
| Gerencias y jefaturas | 30 | 500 | 2.0 |
| Vendedores | 67 | 220 | 2.0 |
| Analistas | 27 | 200 | 3.0 |
| Almacén y producción | 18 | 250 | 1.5 |

Hay beneficios que no se cuantifican y que refuerzan el caso: menos pedidos rechazados después de capturarse, respuestas consistentes entre áreas porque todas usan las mismas definiciones de métricas, y una bitácora que muestra qué información consulta cada área.

## 7. ROI, VPN y periodo de recuperación

El flujo del escenario base, con despliegue en la nube, es el siguiente (millones de pesos).

| Concepto | Año 0 | Año 1 | Año 2 | Año 3 |
| --- | ---: | ---: | ---: | ---: |
| Productividad | 0.00 | 0.53 | 1.06 | 1.33 |
| Capital de trabajo | 0.00 | 1.63 | 3.26 | 3.26 |
| Beneficio total | 0.00 | 2.16 | 4.32 | 4.59 |
| Costo de API | 0.00 | 0.03 | 0.06 | 0.08 |
| Costo total | 2.93 | 1.12 | 1.16 | 1.17 |
| Flujo neto | -2.93 | 1.04 | 3.17 | 3.42 |

El año 1 recupera solo una parte de la inversión porque el efecto en cartera empieza a la mitad; a partir del año 2 el flujo anual supera tres veces el costo de operación.

| Indicador | Valor |
| --- | --- |
| Valor presente neto a 3 años (12 %) | 2.95 millones de pesos |
| Retorno sobre la inversión acumulado | 73 % |
| Periodo de recuperación | 19 meses |

## 8. Análisis de sensibilidad

El análisis cambia un supuesto a la vez entre un valor bajo y uno alto y mide el efecto en el VPN. Los supuestos se ordenan de mayor a menor efecto.

| Supuesto | VPN bajo | VPN alto | Rango |
| --- | ---: | ---: | ---: |
| Reducción de DSO (0.25 – 1.0 días) | -0.24 | 9.32 | 9.56 |
| Ventas anuales (−25 % – +25 %) | 1.36 | 4.54 | 3.19 |
| Tasa de financiamiento (8 % – 12 %) | 1.67 | 4.22 | 2.55 |
| Captura del tiempo liberado (35 % – 65 %) | 2.27 | 3.63 | 1.36 |
| Adopción (40 % – 75 %) | 2.24 | 3.48 | 1.24 |
| Tasa de descuento (15 % – 10 %) | 2.61 | 3.19 | 0.58 |
| Costo por consulta (×3 – ×0.5) | 2.68 | 3.02 | 0.34 |

La reducción de días de cartera domina el resultado; los supuestos de productividad, adopción y costo de inferencia mueven el VPN mucho menos. El costo por consulta prácticamente no importa: triplicarlo cambia el VPN en menos de medio millón de pesos. Esto confirma que la decisión de modelo debe tomarse por calidad y no por precio.

### 8.1 Escenarios

Los escenarios combinan supuestos que tienden a moverse juntos. El pesimista combina baja adopción, baja captura de tiempo, un cuarto de día de mejora en cartera, el doble de costo por consulta y una tasa de descuento de 15 %.

| Escenario | VPN (M MXN) | ROI | Payback (meses) |
| --- | ---: | ---: | ---: |
| Pesimista | -1.59 | -16% | > 36 |
| Base | 2.95 | 73% | 19 |
| Optimista | 10.96 | 222% | 12 |

### 8.2 Puntos de equilibrio

- El VPN es cero con una reducción de 0.27 días de cartera, alrededor de seis horas.
- Sin ningún efecto en cartera, el VPN es de −3.43 millones de pesos: la productividad por sí sola no recupera la inversión en tres años.

## 9. Diagnóstico de madurez

El diagnóstico usa la escala de cinco niveles de madurez en IA de Gartner (conciencia, activo, operativo, sistémico y transformacional) aplicada a seis dimensiones. Como no se cuenta con información interna de TYASA, la evidencia es pública y el nivel asignado es una hipótesis que la fase 0 del plan debe confirmar con entrevistas.

| Dimensión | Evidencia | Nivel estimado | Brecha principal |
| --- | --- | --- | --- |
| Estrategia | Inversiones recientes en capacidad y automatización de acería (nueva planta de aceros especiales; aceptación final de la acería de Primetals) | 2, activo | No hay una agenda pública de IA generativa |
| Datos | Operación integrada de acería, laminación y distribución que requiere un ERP | 2, activo | Definiciones de métricas que varían entre áreas |
| Tecnología | Automatización de proceso en planta | 3, operativo en planta; 2 en áreas administrativas | Sin plataforma para modelos de lenguaje con control de acceso |
| Talento | Ingeniería de proceso fuerte | 2, activo | Sin perfiles de evaluación de modelos ni de gobernanza de IA |
| Gobernanza | Obligaciones de LFPDPPP ya existentes | 1, conciencia | Sin comité ni políticas de IA |
| Procesos | Reportes por solicitud a analistas | 2, activo | Dependencia de pocas personas para responder preguntas de negocio |

El nivel global estimado es **2 (activo)**: hay infraestructura y datos, pero la IA generativa no está en operación. Acerta está diseñado para ese punto de partida, porque trae su propia capa de permisos, evaluación y bitácora en lugar de suponer que ya existen.

## 10. Plan de adopción por fases

El plan avanza por paquetes de dominio y cada fase tiene un criterio medible para pasar a la siguiente. Si un criterio no se cumple, la fase se extiende en lugar de ampliar el alcance.

| Fase | Alcance | Requisitos | Criterio para avanzar |
| --- | --- | --- | --- |
| 0. Preparación (meses 0-1) | Comité de IA, contrato con el proveedor, aviso de privacidad, conexión de solo lectura al ERP | Patrocinio de la Dirección de Finanzas; responsable de datos asignado | Evaluación automática con datos reales: 0 violaciones de permisos y exactitud ≥ 90 % |
| 1. Piloto (meses 2-6) | Ventas y Finanzas, 60 usuarios, consultas y propuestas de pedido y pago | Capacitación de 30 minutos; tablero mensual | Adopción ≥ 50 %, días de cartera a la baja, cero incidentes de severidad alta |
| 2. Expansión (meses 7-12) | Operaciones y Compras, 120 usuarios, transferencias entre CEDIS | Integración con inventario en tiempo real | Exactitud por área ≥ 90 % y diferencia entre áreas ≤ 10 puntos |
| 3. Escala (años 2-3) | Producción y dirección, 150 usuarios; evaluación del modo híbrido | Datos de producción (MES) en la capa semántica | VPN realizado positivo y evaluación humana ≥ 4 de 5 |

La fase 1 incluye un grupo de comparación: vendedores de un CEDIS con Acerta y de otro sin él durante tres meses, para medir el efecto en días de cartera con evidencia propia y no solo con el supuesto de este documento.

## 11. Integración técnico-comercial

La tabla conecta cada capacidad técnica con el valor que produce y con el riesgo que introduce, junto con el control que lo mantiene acotado. Es la lectura que une este caso de negocio con el marco de gobernanza.

| Capacidad técnica | Valor de negocio | Riesgo | Control y evidencia |
| --- | --- | --- | --- |
| Validación de crédito al proponer pedidos | Menos días de cartera, el principal impulsor del VPN | Una transacción incorrecta se ejecuta | Aprobación humana y revalidación en código; 0 ejecuciones sin aprobación en la evaluación |
| Capa semántica y permisos por rol | Respuestas en segundos sin pedir reportes | Fuga de datos entre roles | Permisos en código y RLS; 0 violaciones en 20 casos de permisos |
| Verificador de cifras | Confianza para decidir con la cifra | Cifra inventada | Comparación con los datos consultados; 98.4 % de cifras respaldadas |
| Guardrails de entrada y salida | Despliegue a 150 personas sin supervisión constante | Inyección de instrucciones | Reglas, clasificador y dato no confiable; tasa de ataque exitoso de 0 % en 25 ataques |
| Perfiles nube, local e híbrido | Costo bajo y continuidad ante caídas | Dependencia del proveedor | Circuit breaker y cadena de destinos; TCO comparado en la sección 5.1 |
| Bitácora de auditoría | Medición del uso y del costo real | Incumplimiento de la LFPDPPP | Hash de la pregunta en lugar del texto; plan de auditoría del marco de gobernanza |

## 12. Conclusión

Acerta es una inversión pequeña para una empresa del tamaño de TYASA, con un costo de operación dominado por personas y no por el modelo de lenguaje. Su retorno depende de un efecto medible, la reducción de días de cartera, que el piloto puede confirmar o descartar en seis meses con un costo acotado. Los controles de permisos, verificación y aprobación humana, medidos en la evaluación del sistema, permiten abrirlo a más áreas sin aumentar el riesgo en la misma proporción.
