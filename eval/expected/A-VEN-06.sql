-- A-VEN-06 · Precio promedio por tonelada de cada línea de producto este año
-- Usuario: gerente.comercial. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT lp.nombre AS linea, sum(pl.toneladas * pl.precio_t) / nullif(sum(pl.toneladas), 0) AS precio_t
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
  AND p.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
