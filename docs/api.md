# Contrato de la API — Acerta, copiloto del ERP (demo)

> **Datos sintéticos.** Ninguna cifra de la API representa información real de TYASA.

Base: `http://localhost:8000` (`make api`). Esquema completo y tipos: `docs/openapi.json`
(se regenera con `make openapi`) o `GET /openapi.json` con la API levantada. Los tipos
de los eventos del chat están en `components.schemas.EventoChat`.

## Autenticación

La demo no usa contraseñas: se elige uno de los 9 usuarios marcados `es_demo`. La sesión
es un JWT firmado por el host (`aud = erp-app`, vigencia `SESION_TTL_S`) que se manda en
`Authorization: Bearer <token>`. En cada petición la API vuelve a cargar al usuario de la
base y comprueba que su id y su rol sigan coincidiendo; si no, responde 401.

El token de sesión **no** es el que viaja a las herramientas: el host emite por cada
llamada un contexto firmado distinto (`aud = erp-mcp`, ~2 min). Ninguno de los dos pasa
por el modelo.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/auth/usuarios-demo` | Selector: `[{username, nombre, rol, rol_nombre, area}]` |
| `POST` | `/auth/demo-login` | `{"username": "cfo"}` → `{token, tipo, expira_en_s, usuario}` |
| `GET` | `/auth/yo` | Perfil: rol, accesos por área (`nivel` T/A/P/L, `transaccion`, `datos_personales`) y alcance |

Usuarios: `ceo`, `cfo`, `coo`, `gerente.comercial`, `vendedor`, `jefe.almacen`,
`analista.finanzas`, `jefe.produccion`, `comprador`.

## Chat: `POST /chat` (Server-Sent Events)

```json
{"mensaje": "toneladas de varilla por planta, este trimestre vs el anterior",
 "conversacion_id": null}
```

La respuesta es `text/event-stream`. Cada evento ocupa dos líneas y una en blanco:

```
event: tabla
data: {"id": "toolu_…", "titulo": "…", "columnas": […], "filas": […], …}

```

Orden típico: `ruta` → (`herramienta` inicio/fin, `tabla`, `grafica`, `enlace`,
`transaccion`, `fuentes`, `aclaracion`, `guardrail`)* → `token`* → [`guardrail`] → [`reemplazo`] →
`verificacion` → `fin`. Un `error` puede llegar en cualquier momento y siempre va seguido
de `fin`. Si el guardrail de entrada bloquea el mensaje no hay `ruta`: llegan `guardrail`,
un `token` con la respuesta fija, `verificacion` (`no_aplica`) y `fin`.

**El texto de los `token` es provisional** hasta que llega `verificacion`. El front debe
mostrarlo como borrador ("verificando…"). Si el verificador corrigió la respuesta o se
abstuvo, o si un guardrail de salida cambió el texto, antes de `verificacion` llega
`reemplazo` con el texto definitivo, que sustituye todo lo transmitido. `fin.respuesta` siempre trae el texto definitivo. Para continuar la conversación se manda el
`conversacion_id` que vino en `fin`; una conversación de otro usuario no se puede
continuar (se abre una nueva).

| Evento | Campos | Uso en el front |
| --- | --- | --- |
| `ruta` | `pregunta` (informativa, analitica, navegacional, transaccional, plan, conversacional, fuera_de_tema), `especialista`, `razon` | Etiqueta "pensando como…" |
| `herramienta` | `fase` (`inicio`/`fin`), `id`, `nombre`, `argumentos` (inicio), `ok`, `codigo`, `mensaje` (fin) | Traza de pasos |
| `tabla` | `id`, `titulo`, `columnas[{nombre, etiqueta, tipo: dimension/metrica, unidad}]`, `filas`, `periodo`, `fecha_corte`, `alcance_aplicado`, `advertencias`, `truncado`, `sql`, `parametros`, `consulta` | Tabla + botón "ver consulta" (`sql` con `%s` y `parametros`); `consulta` es la consulta estructurada, para "Fijar en inicio" |
| `grafica` | `id` (el de su tabla), `opcion` | Opción de ECharts; `opcion.visual` dice el tipo (`barras`, `barras_horizontales`, `barras_apiladas`, `lineas`, `area`, `dona`, `mapa_calor`) y el front le da el estilo |
| `tablero` | `accion` (`agregado`/`quitado`), `id_widget`, `titulo` | El copiloto cambió el tablero personal (`agregar_al_tablero`, `quitar_del_tablero`): el inicio se recarga |
| `enlace` | `titulo`, `pantalla`, `filtros`, `ruta` | Botón que abre `GET /erp/{pantalla}?{filtros}` |
| `transaccion` | `id`, `tipo_transaccion`, `resumen`, `detalle`, `validaciones[{regla, ok, detalle}]`, `ejecutable`, `mensaje` | Tarjeta con aprobar/rechazar (`/transacciones/{id}/…`); el botón de aprobar solo si `ejecutable` |
| `guardrail` | `etapa` (entrada, flujo, salida), `reglas`, `accion` (bloqueo, redaccion, aviso), `detalle` | Aviso discreto ("se omitió un dato personal", "mensaje bloqueado") |
| `fuentes` | `id`, `fragmentos[{cita, documento, titulo, seccion, origen, texto, sospechoso}]` | Texto de cada cita al pasar el cursor |
| `aclaracion` | `mensaje`, `candidatos` | Botones con las opciones |
| `token` | `texto` | Texto de la respuesta, en streaming |
| `reemplazo` | `texto` | Sustituye el texto transmitido por el definitivo |
| `verificacion` | `estado` (verificada, corregida, abstencion, sin_contenido, no_aplica), `cifras_revisadas`, `cifras_sin_respaldo`, `citas_revisadas`, `citas_invalidas`, `parrafos_sin_cita`, `afirmaciones_sin_respaldo`, `revision_citas`, `regenerada` | Sello "cifras verificadas"; aviso si hubo abstención |
| `error` | `mensaje` | Aviso; el mensaje nunca incluye detalles internos |
| `fin` | `conversacion_id`, `respuesta`, `pregunta`, `pasos`, `latencia_ms`, `uso{llamadas_llm, tokens_entrada, tokens_salida, tokens_cache_lectura, tokens_cache_escritura, costo_usd, modelos}`, `verificacion`, `guardrails[{etapa, regla, accion, detalle}]`, `datos_sinteticos` | Cierre del turno; costo |

**Límites de consumo (OWASP LLM10).** Antes de abrir el stream, la API revisa dos cuotas
por usuario y, si alguna se agotó, responde `429` (sin stream) con cabecera `Retry-After`:

```json
{"detail": {"codigo": "limite_turnos", "mensaje": "Demasiadas preguntas seguidas. Intenta de nuevo en 42 segundos.", "reintentar_en_s": 41.6}}
```

| `codigo` | Límite | Variable |
| --- | --- | --- |
| `limite_turnos` | Turnos por minuto (ventana deslizante) | `CHAT_TURNOS_POR_MINUTO` (12) |
| `presupuesto_agotado` | USD gastados hoy en el copiloto, según la bitácora | `CHAT_PRESUPUESTO_DIARIO_USD` (5) |

El front muestra `mensaje` tal cual. Un valor de 0 desactiva el límite.

Las citas a documentos aparecen en el texto como `[POL-CRED-01 §3]` (clave del documento
y número de párrafo). Los fragmentos recuperados llegan antes en un evento `fuentes`
(`fragmentos[{cita, documento, titulo, seccion, origen, texto, sospechoso}]`): el front
busca cada cita por `cita` para mostrar el texto. `sospechoso` indica que el fragmento
contiene instrucciones (posible inyección); el texto se muestra como dato, nunca se ejecuta
ni se interpreta como HTML.

Las tablas, gráficas, enlaces y tarjetas se arman **en código** a partir del resultado de
la herramienta: lo que ve el usuario es exactamente lo que devolvió la base, no algo que
el modelo haya transcrito.

## Transacciones: aprobar o rechazar

El copiloto solo **propone**: la herramienta valida y guarda la propuesta, y el chat
emite la tarjeta (`transaccion`). Se ejecuta únicamente cuando el usuario hace clic.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/transacciones?estatus=pendiente&limite=20` | Tus transacciones, de la más reciente a la más antigua |
| `GET` | `/transacciones/{id}` | Una transacción tuya |
| `POST` | `/transacciones/{id}/aprobar` | Revalida y ejecuta |
| `POST` | `/transacciones/{id}/rechazar` | `{"motivo": "…"}` opcional; no escribe nada |

Respuesta: `{id, tipo, estatus, resumen, detalle, validaciones, ejecutable, creada_en,
expira_en, resuelta_en, resultado, motivo, mensaje}`. `estatus` es `pendiente`,
`aprobada`, `rechazada`, `expirada` (no se aprobó en `TRANSACCION_TTL_S`, 30 min por
omisión) o `fallida` (la revalidación no pasó). `resultado` trae lo que se escribió
(`folio` del pedido, `pago_id` y `estatus_factura`, `referencia` de la transferencia).

Al aprobar, la API vuelve a validar existencias, crédito, saldo o referencia con los datos
del momento y escribe con la identidad de la sesión (RLS aplica). Códigos:

- `200`: se ejecutó (`estatus: aprobada`);
- `409` `{codigo, mensaje, transaccion}`: `ya_resuelta` (otro clic llegó antes), `expirada`
  o `fallida` (`transaccion.validaciones` dice qué cambió);
- `404`: no existe o es de otro usuario (misma respuesta en ambos casos);
- `403`: el rol ya no puede ejecutar ese tipo de transacción.

Cada decisión queda en `erp.auditoria` (`transaccion_aprobada`, `_rechazada`, `_fallida`,
`_expirada`) con `supervision_humana = true` y, si se ejecutó, `aprobado_por`.

## Pantallas del ERP

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/erp/pantallas` | Menú: pantallas que el rol puede abrir `[{clave, titulo, area, ruta, filtros[{nombre, etiqueta, tipo, opciones[{valor, etiqueta}], ayuda}]}]`; `tipo` es texto, fecha, si (casilla) u opciones |
| `GET` | `/erp/inicio` | Tablero del rol: hasta 6 tarjetas `{metrica, titulo, unidad, valor, periodo, anterior, periodo_anterior, alcance_aplicado, serie}` (`serie`: últimos 12 meses para la minigráfica), `tendencia` (serie mensual de la métrica principal) y `widgets` del tablero personal `[{id, titulo, visual, tabla, opcion, error}]` |
| `POST` | `/erp/tablero` | Fija una consulta en el inicio: `{titulo, consulta, visual}` → `201 {id, titulo, visual, consulta}`. La consulta se valida y ejecuta con los permisos del usuario antes de guardarse (`403`/`422` si no) |
| `DELETE` | `/erp/tablero/{id}` | Quita una gráfica propia del inicio (`204`; `404` si no es suya o no existe) |
| `GET` | `/erp/{pantalla}` | Tabla con filtros en la query string, más `pagina` y `por_pagina` (≤ 200) |

Pantallas y filtros (los mismos nombres que genera `navegar_a`):

| Pantalla | Área | Filtros |
| --- | --- | --- |
| `pedidos` | ventas | `cliente`, `estatus`, `atrasados=si`, `cedis`, `producto`, `desde`, `hasta`, `folio` |
| `clientes` | ventas | `cliente`, `cedis`, `tipo` |
| `inventario` | operaciones | `cedis`, `producto`, `linea`, `bajo_cobertura=si` |
| `cuentas_por_cobrar` | finanzas | `cliente`, `vencidas=si`, `antiguedad` (`al_corriente`, `1-30`, `31-60`, `61-90`, `90+`) |
| `ordenes_produccion` | produccion | `planta`, `linea_produccion`, `estatus`, `desde`, `hasta` |
| `ordenes_compra` | compras | `proveedor`, `categoria`, `estatus`, `desde`, `hasta` |

Respuesta: `{pantalla, titulo, columnas[{nombre, etiqueta, tipo}], filas, total, pagina,
por_pagina, filtros, campos_ocultos, alcance_aplicado, datos_sinteticos}`.

Permisos, aplicados en código y repetidos por RLS en la base:

- sin acceso al área → `403` `{codigo: "no_disponible"}`;
- nivel A (solo agregados) en una pantalla de registros individuales → `403` `{codigo: "solo_agregados"}`;
- nivel P → se filtra a la cartera, CEDIS o planta del usuario (`alcance_aplicado`);
- columnas confidenciales o restringidas que el nivel no ve → se omiten y se listan en `campos_ocultos`.

Errores: `401` sin sesión, `404` pantalla inexistente, `422` filtro desconocido o valor inválido.

### Tablero personal

Cada usuario puede agregar hasta 8 gráficas a su inicio, pidiéndoselo al copiloto
("agrega a mi inicio las ventas por CEDIS") o con "Fijar en inicio" en una respuesta. Se
guarda la consulta estructurada (`erp.tablero_personal`), no los datos: cada vez que se
abre el inicio la consulta se vuelve a compilar y ejecutar con los permisos vigentes, así
que un widget nunca muestra algo que el rol ya no puede ver (si eso pasa, `error` trae el
motivo). RLS limita la tabla a las filas del propio usuario. No es una transacción del ERP:
no toca pedidos, pagos ni inventario; cada alta y baja queda en la bitácora (`tablero`).

## Otros

`GET /salud` → `{"estado": "ok", "perfil_llm": "cloud"}`.
