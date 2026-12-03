-- A-OPE-06 · ¿Cuánta varilla tenemos en cada CEDIS?
-- Usuario: ceo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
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
SELECT cd.nombre AS cedis, sum(inv.toneladas) AS existencias
FROM inv
JOIN erp.productos pr ON pr.id = inv.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.cedis cd ON cd.id = inv.cedis_id
WHERE split_part(pr.nombre, ' ', 1) = 'Varilla'
GROUP BY 1 ORDER BY 1
