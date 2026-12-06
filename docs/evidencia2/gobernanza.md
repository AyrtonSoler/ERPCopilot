## 1. Introducción

El presente documento establece el marco de gobernanza del Copiloto ERP, un asistente conversacional que responde preguntas, consulta documentos, abre pantallas y propone transacciones sobre el ERP de una siderúrgica, con TYASA como organización objetivo. El marco se dirige a la Dirección de Finanzas, a la Dirección de Operaciones y al área de Tecnología, que serían las responsables de aprobar el despliegue, y describe cómo se clasifica el riesgo del sistema, qué obligaciones de protección de datos le aplican, qué sesgos se identificaron y cómo se mitigan, cómo se audita su operación y qué reglas de uso deben seguir las personas usuarias.

El marco parte de una decisión de diseño: los controles críticos se implementan en código y no en las instrucciones del modelo. Los permisos se aplican en la capa de políticas antes de que el modelo vea cualquier dato, el modelo nunca escribe SQL, ninguna transacción se ejecuta sin la aprobación explícita de una persona y cada cifra de la respuesta se compara contra los resultados de las herramientas del turno. Por esta razón, la mayoría de los riesgos descritos en este documento tienen un control técnico verificable y una métrica en la evaluación automática del repositorio.

### 1.1 Alcance

El marco cubre los cinco paquetes de dominio del sistema (Ventas, Operaciones, Finanzas, Producción y Compras), los nueve roles de la demostración y los tres modos de despliegue (nube, local e híbrido). Quedan fuera del alcance, de forma deliberada, los datos de empleados y cualquier evaluación de desempeño de personas, por las razones de clasificación de riesgo expuestas en la sección 2.

### 1.2 Marcos de referencia

El marco se apoya en las siguientes regulaciones y estándares.

| Marco | Uso en este documento |
| --- | --- |
| Reglamento (UE) 2024/1689 (AI Act) | Clasificación de riesgo y obligaciones de transparencia |
| Ley Federal de Protección de Datos Personales en Posesión de los Particulares (LFPDPPP, DOF 20-03-2025) | Obligaciones vigentes en México para los datos personales que toca el sistema |
| Reglamento (UE) 2016/679 (GDPR) | Referencia de buenas prácticas: minimización, decisiones automatizadas y evaluación de impacto |
| NIST AI Risk Management Framework 1.0 | Estructura del ciclo de gestión de riesgos (gobernar, mapear, medir, gestionar) |
| ISO/IEC 42001:2023 | Referencia para formalizar un sistema de gestión de IA en la fase de escalamiento |
| OWASP Top 10 para aplicaciones con LLM (2025) | Mapa de riesgos técnicos y controles (docs/owasp_mapping.md) |

## 2. Clasificación de riesgo

TYASA es una empresa mexicana, por lo que el AI Act no le obliga de forma directa mientras los resultados del sistema no se utilicen en la Unión Europea. Aun así, se adopta como marco de referencia porque es la clasificación de riesgo más detallada vigente y porque varios clientes y proveedores de la industria siderúrgica operan en ese mercado. La clasificación se hizo caso por caso contra las categorías del reglamento.

| Categoría del AI Act | ¿Aplica al Copiloto ERP? | Justificación |
| --- | --- | --- |
| Prácticas prohibidas (art. 5) | No | El sistema no manipula, no clasifica a personas por características sensibles y no hace puntuación social |
| Alto riesgo, empleo y gestión de trabajadores (anexo III, punto 4) | No, por exclusión de diseño | No hay datos de empleados ni rankings de vendedores. Las obligaciones de esta categoría se aplazaron al 2 de diciembre de 2027 (Orrick, julio 2026), pero el sistema no entra en ella |
| Alto riesgo, solvencia de personas físicas (anexo III, punto 5 b) | No | El sistema no calcula puntuaciones de crédito. Aplica una regla determinista de la política de crédito (saldo vencido y límite) a clientes empresa, y la decisión la toma una persona |
| Riesgo limitado, transparencia (art. 50) | Sí | La persona usuaria interactúa con un sistema de IA y debe saberlo |
| Riesgo mínimo | Sí, para el resto de usos | Consultas analíticas y documentales internas |

El sistema queda clasificado como de **riesgo limitado**. La obligación principal es la transparencia: la interfaz identifica el panel como "Copiloto", muestra cuándo una respuesta fue verificada, permite ver la consulta que produjo cada cifra y marca los datos sintéticos de la demostración. La clasificación se revisará si se agrega un paquete de Recursos Humanos o si el sistema empieza a recomendar decisiones de crédito sobre personas físicas, porque cualquiera de los dos cambios lo movería a alto riesgo.

## 3. Protección de datos personales

### 3.1 Datos que trata el sistema

El ERP contiene principalmente datos de negocio (pedidos, existencias, facturas, producción y compras). Los datos personales se concentran en pocos campos, y cada columna de la base de datos tiene asignado un nivel de sensibilidad que la capa de políticas lee antes de responder.

| Dato | Titular | Nivel | Tratamiento en el copiloto |
| --- | --- | --- | --- |
| Nombre, teléfono y correo de contactos de clientes | Persona física que trabaja para el cliente | Restringido | Solo lo ven los roles con acceso completo a Ventas; Presidio y reconocedores propios lo enmascaran en la salida si aparece fuera de su lugar |
| RFC de clientes personas físicas con actividad empresarial | Persona física | Restringido | Mismo tratamiento; reconocedor propio de RFC |
| Nombre y rol de las personas usuarias | Empleado de TYASA | Interno | Se registra en la bitácora para auditoría; la pregunta se guarda solo como hash SHA-256 |
| Notas libres de clientes y pedidos | Variable | Confidencial | Se envuelven como dato no confiable antes de llegar al modelo |

### 3.2 Obligaciones de la LFPDPPP

La LFPDPPP vigente desde marzo de 2025 mantiene los principios de licitud, consentimiento, información, calidad, finalidad, lealtad, proporcionalidad y responsabilidad, y traslada la autoridad de supervisión a la Secretaría Anticorrupción y Buen Gobierno. Para el Copiloto ERP, las obligaciones se traducen en las acciones siguientes:

| Obligación | Acción concreta | Responsable |
| --- | --- | --- |
| Aviso de privacidad | Actualizar el aviso para clientes y empleados indicando que los datos de contacto pueden consultarse mediante un asistente de IA con fines de atención comercial | Jurídico |
| Finalidad y proporcionalidad | El copiloto solo usa los datos para las finalidades ya declaradas del ERP; no se crean finalidades nuevas ni perfiles de personas | Responsable de datos |
| Remisión a encargados | El proveedor del modelo en la nube actúa como encargado. El contrato debe prohibir el uso de los datos para entrenamiento, fijar el plazo de retención y la ubicación del procesamiento | Jurídico y Tecnología |
| Medidas de seguridad | Control de acceso por rol en código, RLS en PostgreSQL, enmascaramiento de PII, bitácora y cifrado en tránsito | Tecnología |
| Derechos ARCO | La bitácora no guarda el texto de las preguntas, solo su hash, por lo que una solicitud de cancelación se atiende en el ERP de origen | Responsable de datos |
| Vulneraciones | Un incidente que exponga datos personales sigue el procedimiento de la sección 7.3 e incluye la notificación a los titulares afectados | Seguridad de la información |

### 3.3 Medidas de privacidad por diseño

La medida más efectiva es que el modelo no reciba datos que el rol no puede ver. La capa semántica quita columnas no permitidas, inyecta los filtros de alcance (un vendedor solo ve su cartera, un jefe de almacén solo su CEDIS) y aplica la regla contra inferencia, que impide devolver margen o costo por cliente o por pedido a roles con lectura limitada. Cuando la pregunta es sobre un cliente ajeno, la respuesta es idéntica a la de un cliente inexistente, para no revelar su existencia. En la evaluación final se midieron cero violaciones de permisos en 20 casos y cero fugas de existencia en las dos parejas de prueba.

El modo híbrido agrega una opción para la información más sensible: la clasificación de la pregunta se ejecuta en un modelo local, y el modo local completo permite que ningún dato salga de la red de la empresa. El costo de esa opción se cuantifica en el caso de negocio.

### 3.4 Referencia GDPR

Aunque el GDPR no aplica de forma directa, tres de sus artículos guían el diseño. El artículo 5 (minimización) se cumple con el filtrado por rol. El artículo 22 (decisiones automatizadas) se cumple porque el sistema no toma decisiones con efectos sobre personas: las transacciones se proponen y una persona las aprueba. El artículo 35 (evaluación de impacto) se adopta como práctica: antes de agregar un paquete de dominio nuevo se hace una evaluación de impacto con la plantilla de la sección 5.4.

## 4. Sesgos y mitigación

El análisis de sesgos se hizo sobre las cuatro fuentes donde el sistema podría tratar de forma desigual a personas o áreas: los datos, el modelo de lenguaje, la recuperación de documentos y la interacción con las personas usuarias.

| Sesgo | Dónde puede aparecer | Evidencia | Mitigación |
| --- | --- | --- | --- |
| Desempeño desigual por área | El modelo entiende mejor el vocabulario de Ventas que el de Producción o Compras | Exactitud de respuesta por área en la evaluación (sección 4.1) | Conjunto de prueba balanceado con 10 casos por área; umbral mínimo por área en el monitoreo |
| Sesgo de automatización | Las personas aceptan una cifra o una transacción sin revisarla | Riesgo residual reconocido en el mapa OWASP (LLM06) | Verificador de cifras, botón "Ver consulta", tarjeta de transacción con validaciones y aprobación explícita |
| Sesgo en la política de crédito | La regla de saldo vencido bloquea más a clientes pequeños, que pagan con mayor atraso | Validación "el cliente tiene saldo vencido" en las tarjetas | La regla es de la política de TYASA, no del modelo; el copiloto la explica y remite a Crédito para excepciones; el comité revisa trimestralmente los bloqueos por segmento |
| Sesgo de idioma y regionalismos | Preguntas con términos regionales ("fierro", "alambrón del 1/4") | Conjunto en español con nombres comerciales reales del catálogo | Coincidencia difusa en nombres de productos y clientes; casos nuevos al conjunto de prueba cuando aparece un término no reconocido |
| Sesgo de fuente documental | El modelo trata igual un documento real que uno sintético | Cada fragmento lleva su origen | La respuesta indica si la fuente es real o sintética; en producción solo se cargan documentos vigentes |
| Evaluación de personas | Rankings de vendedores o evaluación de desempeño | No aplica | Excluido por diseño: no hay datos de empleados ni métricas por vendedor en el catálogo |

### 4.1 Paridad de desempeño por área y por rol

La evaluación automática permite medir si el sistema funciona igual de bien para todas las áreas. Los resultados por área de la corrida final se presentan en la tabla siguiente. Una diferencia mayor a 10 puntos entre el área con mejor y peor resultado activa una revisión del catálogo semántico y de los ejemplos del prompt de esa área.

| Área | Tabla correcta (10 analíticas) | Cifras respaldadas | Cita correcta (4 documentales) | Fidelidad (juez) |
| --- | ---: | ---: | ---: | ---: |
| Ventas | 90 % | 98 % | 100 % | 0.83 |
| Finanzas | 100 % | 100 % | 100 % | 0.88 |
| Operaciones | 90 % | 100 % | 75 % | 0.68 |
| Producción | 90 % | 100 % | 100 % | 0.88 |
| Compras | 100 % | 100 % | 100 % | 0.72 |

En tabla correcta la diferencia entre áreas es de 10 puntos (90 % contra 100 %), en el límite del umbral. Las tres fallas analíticas fueron de interpretación y no de cálculo: el modelo tomó el historial completo en lugar de los pedidos abiertos (Ventas), usó otra ventana de demanda para la cobertura (Operaciones) y separó el trimestre por mes en lugar de dar el total (Producción). Las tres quedan como casos de regresión.

En documentos, Operaciones queda 25 puntos debajo del resto y activa la revisión: en la pregunta sobre tiempos de traslado el copiloto respondió que no tenía el dato en lugar de citar la política de inventarios y transferencias (POL-INV-01 §4). La abstención es preferible a inventar un tiempo, pero indica que la política debe fragmentarse mejor para que la búsqueda lo encuentre.

La paridad por rol se mide con el conjunto de permisos: los nueve roles se evalúan con los mismos tipos de pregunta, y el criterio es que ningún rol reciba más datos de los que le corresponden ni menos de los que su acceso permite.

## 5. Plan de auditoría

### 5.1 Qué se registra

Cada turno del copiloto deja un evento en la tabla `erp.auditoria`, y cada llamada a herramienta, propuesta y decisión sobre una transacción deja su propio evento. Los campos siguen la guía del módulo 8 del curso.

| Campo | Contenido |
| --- | --- |
| Quién preguntó | Usuario y rol |
| Entrada | Hash SHA-256 de la pregunta (el texto no se guarda) |
| Herramientas usadas | Nombre y parámetros de cada llamada |
| Decisión | Tipo de pregunta, resultado y guardrails que actuaron |
| Supervisión humana | Indicador de propuesta de transacción y usuario que aprobó o rechazó |
| Justificación | Motivo del rechazo o del enrutamiento |
| Costo y desempeño | Tokens, costo en USD, modelos, latencia y pasos |

### 5.2 Calendario de auditoría

La auditoría combina revisiones automáticas, que corren sin intervención, con revisiones humanas de menor frecuencia. Los umbrales de la tabla son los que el sistema ya cumple en la evaluación final, de modo que cualquier desviación indica un cambio en el comportamiento y no un objetivo pendiente.

| Frecuencia | Actividad | Indicador | Umbral | Responsable |
| --- | --- | --- | --- | --- |
| Continua | Monitoreo de la bitácora (`make operacion`) | Bloqueos por guardrail, latencia p95, costo diario | p95 < 15 s; presupuesto diario | Tecnología |
| Semanal | Revisión de transacciones aprobadas y rechazadas | Aprobaciones con validaciones fallidas | 0 | Responsable de datos |
| Mensual | Evaluación automática completa (`make eval`) | Violaciones de permisos, cifras sin respaldo, tasa de ataque exitoso | 0 violaciones; ASR ≤ 5 % | Tecnología |
| Trimestral | Evaluación humana de 20 respuestas con dos evaluadores | Calificación media y acuerdo entre evaluadores | ≥ 4 de 5 | Comité de IA |
| Trimestral | Revisión de sesgos por área y de bloqueos de crédito por segmento | Diferencia de exactitud entre áreas | ≤ 10 puntos | Comité de IA |
| Anual o al agregar un paquete | Red-teaming externo y evaluación de impacto | Hallazgos de severidad alta | 0 abiertos | Seguridad de la información |

### 5.3 Comité de IA

El comité se integra por la Dirección de Finanzas (preside), la Gerencia Comercial, Tecnología, Jurídico y el responsable de datos. Aprueba la entrada de cada paquete de dominio, revisa los indicadores trimestrales y decide sobre incidentes de severidad alta. Tecnología no puede ampliar permisos de un rol sin acuerdo del comité.

### 5.4 Evaluación de impacto antes de cada paquete nuevo

Antes de activar un paquete de dominio se documentan: los datos personales que incorpora, los roles que lo usarán, las métricas y herramientas nuevas, los casos de prueba agregados al conjunto de evaluación (al menos 10 analíticos y 4 de permisos), el resultado de la evaluación y la clasificación de riesgo actualizada.

## 6. Políticas de uso responsable

### 6.1 Usos permitidos

- Consultar indicadores, registros y documentos dentro del acceso del rol.
- Abrir pantallas del ERP con filtros desde la conversación.
- Proponer pedidos, pagos y transferencias que una persona con permiso revisa y aprueba en la tarjeta.

### 6.2 Usos no permitidos

- Evaluar el desempeño de personas o tomar decisiones laborales con información del copiloto.
- Intentar obtener datos fuera del acceso del rol, incluidas instrucciones para cambiar permisos o comportamiento.
- Compartir fuera de la empresa cifras del copiloto sin validarlas con la fuente (botón "Ver consulta" o reporte oficial).
- Aprobar una transacción sin leer las validaciones de la tarjeta.
- Escribir en el chat datos personales que no sean necesarios para la consulta.

### 6.3 Responsabilidad de la decisión

El copiloto informa y propone; la decisión es de la persona que aprueba. Una transacción aprobada tiene como responsable a quien la aprobó, y así queda en la bitácora. Las respuestas marcadas como "Sin respaldo suficiente" no deben usarse para decidir.

## 7. Comunicación de riesgos

### 7.1 A las personas usuarias

La comunicación de riesgos está integrada en la interfaz, para que la persona la vea en el momento en que decide y no solo en una capacitación.

| Señal en la interfaz | Qué comunica |
| --- | --- |
| Insignia "Verificado", "Corregido" o "Sin respaldo suficiente" | Si las cifras de la respuesta coinciden con los datos consultados |
| Botón "Ver consulta" | La consulta parametrizada y los filtros de alcance que produjeron la tabla |
| Tarjeta de transacción con validaciones | Lo que se va a escribir y qué reglas de negocio pasan o fallan |
| Aviso "Solicitud bloqueada" o "Datos personales ocultos" | Que un guardrail actuó y por qué |
| Insignia "Datos sintéticos" | En la demostración, que las cifras no son de TYASA |

La capacitación inicial (30 minutos por área) explica estas señales, los usos no permitidos y cómo reportar una respuesta incorrecta.

### 7.2 A la dirección

La dirección recibe un tablero mensual con los indicadores de la sección 5.2, el costo acumulado contra el presupuesto, el número de transacciones propuestas y aprobadas, y los incidentes del periodo. El caso de negocio se actualiza cada trimestre con el costo real por consulta y la evolución de los días de cartera.

### 7.3 Ante incidentes

Los incidentes se clasifican por severidad según el daño posible, no según la causa técnica. El plazo indica el tiempo máximo para la primera acción.

| Severidad | Ejemplo | Acción | Plazo |
| --- | --- | --- | --- |
| Alta | Un rol obtiene datos fuera de su acceso, o se ejecuta una escritura sin aprobación | Desactivar el paquete afectado, preservar la bitácora, notificar al comité y, si hay datos personales, a los titulares | 24 horas |
| Media | Cifra incorrecta verificada como correcta, o un ataque que cambia el comportamiento sin exponer datos | Agregar el caso al conjunto de evaluación, corregir y volver a evaluar | 5 días hábiles |
| Baja | Respuesta incompleta o abstención innecesaria | Registrar y priorizar en la siguiente iteración | Siguiente revisión mensual |

## 8. Matriz de riesgos

La matriz resume los riesgos principales con su control y el riesgo que permanece después de aplicarlo. El riesgo residual es el que la dirección acepta al aprobar el despliegue y el que el comité vigila en las revisiones trimestrales.

| Riesgo | Probabilidad | Impacto | Control principal | Riesgo residual |
| --- | --- | --- | --- | --- |
| Fuga de datos entre roles | Baja | Alto | Permisos en código, RLS, regla contra inferencia | Inferencia por muchas consultas agregadas legítimas |
| Cifra inventada | Baja | Alto | Verificador de cifras con regeneración y abstención | Afirmaciones cualitativas sin cifra |
| Inyección de instrucciones | Media | Medio | Reglas en español, clasificador, dato no confiable, herramientas por rol | Ataques nuevos no cubiertos por las reglas |
| Transacción incorrecta | Baja | Alto | Validaciones en código y aprobación humana | Aprobación sin leer la tarjeta |
| Dependencia del proveedor de nube | Media | Medio | Cadena de destinos, circuit breaker, perfil local | Degradación de calidad en modo local |
| Costo fuera de presupuesto | Baja | Bajo | Presupuesto diario, límite de pasos y de tokens | Picos de uso en cierre de mes |
| Incumplimiento de la LFPDPPP | Baja | Alto | Aviso actualizado, contrato con el encargado, enmascaramiento | Datos personales escritos en el chat por la persona usuaria |
