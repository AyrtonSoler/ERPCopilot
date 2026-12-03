-- A-OPE-04 · ¿Cuántos días de cobertura tengo de varilla de 3/8?
-- Usuario: jefe.almacen. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
WITH demanda AS (
  SELECT pl.producto_id, p.cedis_id, sum(pl.toneladas) AS t
  FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id
  WHERE p.estatus <> 'cancelado' AND p.fecha > DATE '2026-11-30' - 30
  GROUP BY 1, 2
), inv AS (
  SELECT e.producto_id, e.cedis_id, e.toneladas, coalesce(d.t, 0) AS demanda_30d
  FROM erp.existencias e
  LEFT JOIN demanda d ON d.producto_id = e.producto_id AND d.cedis_id = e.cedis_id
)
SELECT sum(inv.toneladas) / nullif(sum(inv.demanda_30d) / 30.0, 0) AS cobertura
FROM inv
JOIN erp.productos pr ON pr.id = inv.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.cedis cd ON cd.id = inv.cedis_id
WHERE cd.clave = 'SIL' AND pr.sku = 'VAR-038'
