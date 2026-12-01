# Front del Copiloto ERP

PWA en React 19 + Vite + TypeScript + Tailwind 4 + ECharts. Consume la API descrita en
[`docs/api.md`](../docs/api.md). **Los datos que muestra son sintéticos**; la etiqueta
"Datos sintéticos" aparece en el selector, en cada pantalla y en el copiloto.

```bash
npm ci            # o: make front-setup
npm run dev       # http://localhost:5173; /api se reenvía a http://localhost:8000 (API_URL lo cambia)
npm test          # Vitest
npm run lint      # tsc + ESLint
npm run build     # dist/ con service worker y manifiesto
```

## Pantallas

| Ruta | Qué muestra |
| --- | --- |
| (sin sesión) | Selector de los 9 usuarios de demo (`GET /auth/usuarios-demo`, `POST /auth/demo-login`) |
| `/inicio` | Indicadores del rol (`GET /erp/inicio`), sus pantallas y sus accesos por área |
| `/ventas/pedidos`, `/ventas/clientes`, `/operaciones/inventario`, `/finanzas/cuentas-por-cobrar`, `/produccion/ordenes`, `/compras/ordenes` | Una sola pantalla genérica de tabla con filtros (`PantallaTabla`) |
| `/transacciones` | Transacciones propias, con aprobar/rechazar para las pendientes |

El menú y los filtros de cada pantalla los describe el servidor (`GET /erp/pantallas`):
el front no decide qué puede ver un rol. Los filtros viven en la URL, así que el enlace
profundo de un evento `enlace` del chat (`/ventas/pedidos?cliente=C0001&atrasados=si`)
abre la pantalla ya filtrada, y una URL filtrada se puede copiar o recargar.

## Copiloto

`src/chat/PanelChat.tsx` envía cada mensaje a `POST /chat` y lee el SSE con `fetch`
(`src/api/sse.ts`; `EventSource` no admite POST ni cabeceras). Cada evento se aplica al
turno con una función pura, `aplicarEvento` (`src/chat/estado.ts`):

| Evento | En pantalla |
| --- | --- |
| `token` | Texto atenuado: es provisional hasta `verificacion` |
| `reemplazo` | Sustituye el texto (corrección o abstención del verificador) |
| `verificacion` | Insignia "Cifras verificadas", "Corregida" o "Sin respaldo" |
| `tabla` + `grafica` | Tabla con su gráfica de ECharts y el botón "Ver consulta" (SQL y parámetros) |
| `enlace` | Tarjeta que abre la pantalla filtrada |
| `transaccion` | Tarjeta con el detalle, las validaciones y Aprobar / Rechazar (solo si es ejecutable) |
| `fuentes` | Texto de cada cita `[CLAVE §n]`, que se abre al tocarla |
| `aclaracion` | Botones con los candidatos |
| `guardrail` | Aviso de bloqueo, redacción o advertencia |
| `herramienta`, `ruta`, `fin` | Progreso y "Detalles del turno" (latencia, tokens, costo) |

Decisiones de seguridad del lado del cliente:

- La identidad la pone el servidor: el front solo guarda el token (en `sessionStorage`).
- Nada se escribe sin el clic en **Aprobar**; si el servidor rechaza al revalidar (409,
  403), la tarjeta muestra el motivo y el estatus real.
- El Markdown de las respuestas y de los fragmentos no interpreta HTML; los enlaces de un
  fragmento recuperado (dato no confiable) se muestran como texto.
- El service worker solo guarda la aplicación; los datos del ERP y del chat siempre van
  a la red con la sesión.

## Estructura

```
src/
  api/       tipos del contrato, cliente HTTP, lector de SSE
  sesion/    sesión de demo y menú del rol
  erp/       selector, inicio, pantalla de tabla, transacciones
  chat/      panel, estado del turno, tabla/gráfica, tarjeta de transacción, citas
  ui/        formato es-MX y piezas comunes
```
