# Servidores MCP y herramientas del ERP (Fase 3)

> Datos **sintéticos** de demostración; no representan cifras de TYASA.

El copiloto no toca la base directamente: todo pasa por herramientas con
entrada y salida Pydantic, expuestas por dos servidores MCP: `erp_server.py`
(datos del ERP) y `docs_server.py` (`buscar_documentos`, Fase 5). Los dos usan
la misma envoltura de identidad; `ClienteERP` habla con ambos y le presenta al
modelo una sola lista de herramientas.

```
LLM ──(nombre + argumentos de negocio)──► host / ClienteERP ──(call_tool + _meta.contexto=JWT)──► erp_server
                                              │ filtra por rol                                      │ verifica JWT
                                              │ lo que no puede usar                                │ carga usuario de la BD
                                              │ ni se le ofrece al LLM                              │ invocar(): permisos,
                                              ▼                                                     ▼ validación, auditoría
                                         ResultadoHerramienta  ◄──────────────────────────  backend/tools + packs/*
                                                                                                    │ transacción erp_app
                                                                                                    ▼ (RLS + alcance)
                                                                                               PostgreSQL
```

## Identidad: la pone el host, no el modelo

- Los esquemas de entrada **no tienen** usuario, rol ni token (hay una prueba
  que lo revisa).
- `ClienteERP.llamar` adjunta en `_meta.contexto` un JWT HS256 de vida corta
  (`CONTEXTO_TTL_S`, 120 s) con `sub`, `uid` y `rol`, firmado con `JWT_SECRET`,
  `aud=erp-mcp` (`backend/auth/tokens.py`).
- El servidor verifica firma, vencimiento, audiencia y emisor, **vuelve a cargar
  al usuario de la base** y rechaza si `uid` o `rol` no coinciden. Sin contexto
  válido responde `contexto_invalido` y no ejecuta nada.

## Registro por rol (dos capas)

1. **Host:** `ClienteERP.herramientas()` lee el `meta` que publica cada
   herramienta (`area`, `tipo`, `entidad`) y conserva solo las que el rol puede
   usar (`motivo_no_permitida` en `backend/tools/base.py`):
   - genéricas (`area: general`): todos los roles;
   - de un paquete: solo si el rol tiene acceso al área;
   - de entidad (registros concretos): no para nivel A (solo agregados);
   - transacciones: solo con permiso de transacción en el área.
   Una herramienta sin `area` publicada no se ofrece (falla cerrada).
2. **Servidor:** `invocar` repite la revisión en cada llamada. Si el host se
   equivoca y envía una herramienta que el rol no tiene, se rechaza igual.

| Rol | Herramientas de paquete |
| --- | --- |
| CEO | `buscar_producto`, `buscar_cedis`, `ver_existencias`, `ver_linea` |
| CFO | + `ver_cuenta_cliente`, `ver_factura` |
| COO | `buscar_producto`, `buscar_cedis`, `ver_existencias`, `ver_linea`, `ver_orden_produccion`, `buscar_proveedor`, `ver_orden_compra` |
| Gerente comercial | `buscar_cliente`, `buscar_producto`, `ver_pedido`, `crear_pedido`, `ver_existencias`, `buscar_cedis`, `ver_cuenta_cliente`, `ver_factura` |
| Vendedor | `buscar_cliente`, `buscar_producto`, `ver_pedido`, `crear_pedido`, `ver_existencias`, `buscar_cedis` |
| Jefe de almacén | `ver_existencias`, `buscar_cedis`, `transferir_inventario`, `ver_linea`, `ver_orden_produccion`, `buscar_proveedor`, `ver_orden_compra` |
| Analista de finanzas | `buscar_cliente`, `buscar_producto`, `ver_pedido`, `ver_cuenta_cliente`, `ver_factura`, `registrar_pago`, `buscar_proveedor`, `ver_orden_compra` |
| Jefe de producción | `ver_linea`, `ver_orden_produccion`, `ver_existencias`, `buscar_cedis`, `buscar_proveedor`, `ver_orden_compra` |
| Comprador | `buscar_proveedor`, `ver_orden_compra`, `ver_existencias`, `buscar_cedis` |

Todos reciben además `consultar_metrica`, `describir_catalogo` y `navegar_a`.

## Sobre de respuesta

Toda herramienta responde `ResultadoHerramienta`:

```json
{"ok": false, "herramienta": "buscar_cliente", "datos": null,
 "codigo": "no_encontrado", "mensaje": "No encontré cliente que coincida con «…» dentro de tu alcance.",
 "candidatos": []}
```

| `codigo` | Cuándo |
| --- | --- |
| `no_disponible`, `confidencial`, `solo_agregados`, `sin_alcance` | Permisos (mismos códigos que la capa semántica). |
| `no_encontrado` | Nada dentro del alcance. **Idéntico** si el registro es ajeno o no existe. |
| `aclaracion` | Nombre ambiguo; `candidatos` trae las opciones (siempre dentro del alcance). |
| `entrada_invalida` | Argumentos que no validan (campos extra incluidos) o consulta inválida. |
| `contexto_invalido` | JWT ausente, vencido, falsificado o que no corresponde al usuario. |
| `error_interno` | Falla inesperada; el mensaje es genérico y el detalle queda en la bitácora. |

Los rechazos vuelven como datos (no como excepción MCP) para que el
orquestador los explique sin inventar.

## Qué protege cada herramienta

- **Alcance (nivel P):** los candidatos de la búsqueda difusa se leen ya
  filtrados (`backend/policy/alcance.py`, el mismo filtro que usa el
  compilador) y RLS lo vuelve a aplicar en la base.
- **Campos sensibles:** `solo_visibles` quita columnas confidenciales o
  restringidas según el nivel y `datos_personales`, y las lista en
  `campos_ocultos`, de modo que el modelo pueda decir "no tengo acceso" en vez
  de inventar.
- **Texto libre** (`clientes.notas`, `pedidos.comentarios`,
  `proveedores.notas`): llega envuelto en `<dato_no_confiable origen="…">`, con
  `<` y `>` neutralizados para que no se pueda cerrar la etiqueta.
- **Búsqueda difusa** (`backend/tools/difuso.py`, rapidfuzz): la clave o SKU
  exactos ganan; las medidas (3/8, cal. 26) deben coincidir exactamente; el
  giro ("Distribuidora", "Ferretería") no basta para sugerir un candidato; si
  hay empate se piden aclaraciones en lugar de adivinar.

## Transacciones: solo propuestas

`crear_pedido` (Ventas), `transferir_inventario` (Operaciones) y
`registrar_pago` (Finanzas) resuelven entidades dentro del alcance, validan
reglas de negocio (existencias, cartera vencida, crédito, saldo, referencia
única, rangos) y guardan la propuesta en `erp.transacciones_pendientes` con
estatus `pendiente`, más un evento `transaccion_propuesta` en `erp.auditoria`.
**No escriben en tablas del ERP** y no existe herramienta para aprobar: eso lo
hace la persona en la tarjeta de confirmación, con `POST /transacciones/{id}/aprobar`.
Al aprobar, `backend/tools/aprobacion.py` revalida las mismas reglas con los
datos del momento y escribe con la identidad del usuario (ver
`backend/copilot/README.md`, "Transacciones: aprobación").

## Robustez y auditoría

- Conexión a la base con reintentos (tenacity: 3 intentos, espera exponencial
  con jitter) ante `OperationalError`; si la base sigue caída, mensaje genérico.
- Cada llamada deja un evento `herramienta` en `erp.auditoria` con usuario,
  rol, parámetros y decisión.

## Uso

```bash
# Servidor por stdio (lo lanza el host en la Fase 4)
uv run python -m backend.mcp_servers.erp_server

# Pruebas (requieren `make db`)
uv run pytest tests/mcp tests/tools tests/auth
```
