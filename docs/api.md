# Contrato de la API — Copiloto ERP (demo)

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
`transaccion`, `aclaracion`)* → `token`* → [`reemplazo`] → `verificacion` → `fin`. Un
`error` puede llegar en cualquier momento y siempre va seguido de `fin`.

**El texto de los `token` es provisional** hasta que llega `verificacion`. El front debe
mostrarlo como borrador ("verificando…"). Si el verificador corrigió la respuesta o se
abstuvo, antes de `verificacion` llega `reemplazo` con el texto definitivo, que sustituye
todo lo transmitido. `fin.respuesta` siempre trae el texto definitivo. Para continuar la conversación se manda el
`conversacion_id` que vino en `fin`; una conversación de otro usuario no se puede
continuar (se abre una nueva).

| Evento | Campos | Uso en el front |
| --- | --- | --- |
| `ruta` | `pregunta` (informativa, analitica, navegacional, transaccional, plan, conversacional, fuera_de_tema), `especialista`, `razon` | Etiqueta "pensando como…" |
| `herramienta` | `fase` (`inicio`/`fin`), `id`, `nombre`, `argumentos` (inicio), `ok`, `codigo`, `mensaje` (fin) | Traza de pasos |
| `tabla` | `id`, `titulo`, `columnas[{nombre, etiqueta, tipo: dimension/metrica, unidad}]`, `filas`, `periodo`, `fecha_corte`, `alcance_aplicado`, `advertencias`, `truncado`, `sql`, `parametros` | Tabla + botón "ver consulta" (`sql` con `%s` y `parametros`) |
| `grafica` | `id` (el de su tabla), `opcion` | `echarts.setOption(opcion)` |
| `enlace` | `titulo`, `pantalla`, `filtros`, `ruta` | Botón que abre `GET /erp/{pantalla}?{filtros}` |
| `transaccion` | `id`, `tipo_transaccion`, `resumen`, `detalle`, `validaciones[{regla, ok, detalle}]`, `ejecutable`, `mensaje` | Tarjeta con aprobar/rechazar (la aprobación llega en la Fase 6) |
| `aclaracion` | `mensaje`, `candidatos` | Botones con las opciones |
| `token` | `texto` | Texto de la respuesta, en streaming |
| `reemplazo` | `texto` | Sustituye el texto transmitido por el definitivo |
| `verificacion` | `estado` (verificada, corregida, abstencion, sin_contenido, no_aplica), `cifras_revisadas`, `cifras_sin_respaldo`, `citas_revisadas`, `citas_invalidas`, `parrafos_sin_cita`, `afirmaciones_sin_respaldo`, `revision_citas`, `regenerada` | Sello "cifras verificadas"; aviso si hubo abstención |
| `error` | `mensaje` | Aviso; el mensaje nunca incluye detalles internos |
| `fin` | `conversacion_id`, `respuesta`, `pregunta`, `pasos`, `latencia_ms`, `uso{llamadas_llm, tokens_entrada, tokens_salida, tokens_cache_lectura, tokens_cache_escritura, costo_usd, modelos}`, `verificacion`, `datos_sinteticos` | Cierre del turno; costo |

Las citas a documentos aparecen en el texto como `[POL-CRED-01 §3]` (clave del documento
y número de párrafo); el front puede convertirlas en enlaces al fragmento. Los resultados
de `buscar_documentos` llegan en los eventos `herramienta` y traen `titulo`, `seccion`,
`origen` (real o sintético) y el texto de cada fragmento.

Las tablas, gráficas, enlaces y tarjetas se arman **en código** a partir del resultado de
la herramienta: lo que ve el usuario es exactamente lo que devolvió la base, no algo que
el modelo haya transcrito.

## Pantallas del ERP

| Método | Ruta | Descripción |
| --- | --- | --- |
| `GET` | `/erp/pantallas` | Menú: pantallas que el rol puede abrir `[{clave, titulo, area}]` |
| `GET` | `/erp/inicio` | Tablero del rol: hasta 6 tarjetas `{metrica, titulo, unidad, valor, periodo, anterior, periodo_anterior, alcance_aplicado}` |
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

## Otros

`GET /salud` → `{"estado": "ok", "perfil_llm": "cloud"}`.
