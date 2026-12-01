-- A-VEN-04 · ¿Cuántos pedidos atrasados tienen mis clientes?
-- Usuario: vendedor. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
-- Alcance del vendedor: solo su cartera (vendedor_id = 5).
SELECT count(DISTINCT p.id) FILTER (WHERE p.estatus IN ('abierto', 'surtido_parcial') AND p.fecha_entrega_comprometida < DATE '2026-11-30') AS atrasados
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
  AND p.vendedor_id = 5
