-- A-VEN-09 · ¿Cuántas toneladas de varilla llevamos vendidas este año?
-- Usuario: ceo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(pl.toneladas) AS toneladas
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
  AND split_part(pr.nombre, ' ', 1) = 'Varilla' AND p.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
