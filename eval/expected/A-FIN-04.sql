-- A-FIN-04 · ¿Qué margen bruto porcentual llevamos este mes?
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(pl.toneladas * (pl.precio_t - pl.costo_t)) / nullif(sum(pl.toneladas * pl.precio_t), 0) AS margen_pct
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
  AND p.fecha BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
