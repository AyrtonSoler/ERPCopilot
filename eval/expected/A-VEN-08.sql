-- A-VEN-08 · Compara las ventas netas por tipo de cliente de este trimestre contra el anterior
-- Usuario: gerente.comercial. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('quarter', p.fecha), 'YYYY-"T"Q') AS trimestre,
       cl.tipo AS tipo_cliente, sum(pl.toneladas * pl.precio_t) AS ventas_netas
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
  AND p.fecha BETWEEN DATE '2026-07-01' AND DATE '2026-11-30'
GROUP BY 1, 2 ORDER BY 1, 2
