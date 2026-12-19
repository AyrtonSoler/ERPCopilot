# Capa semántica y políticas de acceso

El LLM **nunca escribe SQL**. Para pedir datos analíticos produce una `ConsultaEstructurada`: métricas, dimensiones, filtros, periodo, orden y límite. El compilador la valida contra el catálogo y contra el rol del usuario, y solo entonces genera SQL parametrizado.

```
ConsultaEstructurada (LLM) ─┐
Usuario (host, JWT) ────────┼─> compiler.compilar ──> SQL + parámetros ──> executor (erp_app + RLS)
catálogo YAML + roles.yaml ─┘
```

## Archivos

| Archivo | Qué define |
| --- | --- |
| `semantic/hechos.yaml` | **Modelo canónico**: mapeo de tablas físicas a hechos con llaves canónicas. Para otra empresa se reescribe este archivo, no el agente |
| `semantic/dimensiones.yaml` | Dimensiones canónicas, marcadas como *agregado* o *entidad* |
| `packs/<area>/metrics.yaml` | Métricas de cada paquete de dominio: simples (`expr` sobre un hecho) o derivadas (`formula` sobre otras métricas) |
| `policy/roles.yaml` | Matriz de acceso de los 9 roles |
| `semantic/compiler.py` | Validación, permisos y generación de SQL |
| `semantic/executor.py` | Ejecución de solo lectura con la identidad declarada para RLS |
| `semantic/descubrimiento.py` | Catálogo visible por rol (base de `describir_catalogo`) |
| `db/rls.sql` | Rol `erp_app` y seguridad a nivel de fila (segunda defensa) |

## Niveles de acceso

| Nivel | Filas | Confidencial (margen, costo, descuentos, gasto) | Desglose o filtro por entidad (cliente, pedido, factura, proveedor) |
| --- | --- | --- | --- |
| **T** | Toda el área | Sí | Sí |
| **A** | Toda el área | Sí, solo agregado | **No** |
| **P** | Solo su alcance (cartera, CEDIS o planta) | No | Sí, dentro del alcance |
| **L** | Toda el área | No | Sí |
| (ausente) | El paquete no se carga | — | — |

- **Derivadas:** una métrica derivada exige el permiso de **cada** componente. Por ejemplo, `cumplimiento_presupuesto` requiere Finanzas (presupuesto) y Ventas (ventas netas).
- **Regla contra inferencia:** una métrica con un componente confidencial solo se devuelve por entidad si ese componente se lee con nivel T. Con eso no se puede calcular el margen de un cliente cruzando dos consultas permitidas, porque ningún rol sin T obtiene el costo por cliente. Lo verifica una prueba exhaustiva sobre todos los roles, métricas y dimensiones (`tests/semantic/test_compiler.py`).
- **Alcance P:** el compilador inyecta el filtro (`vendedor_id`, CEDIS o planta) en cada hecho. Si el hecho no permite aplicarlo, la consulta se rechaza: falla cerrada.
- **Existencia oculta:** una consulta sin resultados dentro del alcance responde con el mismo mensaje exista o no el registro, así que no confirma si un cliente ajeno existe.
- **Sin dimensión "vendedor":** el sistema no hace rankings ni evaluaciones de personas, porque RH está fuera del alcance (AI Act).

## Segunda defensa: RLS en PostgreSQL

La aplicación se conecta como `erp_app`, un rol sin privilegios. En cada transacción declara `app.rol`, `app.usuario_id` y, solo para vendedores, `app.vendedor_id`.

- Las políticas de `clientes`, `pedidos`, `pedido_lineas`, `contactos`, `facturas` y `pagos` limitan las filas a la cartera del vendedor aunque alguien se salte el compilador.
- Sin identidad declarada no se ve ninguna fila. Tampoco con un rol que no está en la matriz, ni como vendedor sin `app.vendedor_id`: la restricción depende de `app.rol`, no de si la variable viene vacía.
- La identidad vive solo durante la transacción de solo lectura del ejecutor.

## Ejemplo

```python
ConsultaEstructurada(
    metricas=["ventas_netas", "ventas_netas_presupuesto", "cumplimiento_presupuesto"],
    dimensiones=["linea", "mes"],
    periodo={"relativo": "trimestre_actual_y_anterior"},
)
```

Los periodos relativos se resuelven contra la **fecha de corte** del ERP (`erp.fecha_corte()`), no contra el reloj, para que los resultados sean reproducibles.
