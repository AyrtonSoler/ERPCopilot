-- A-VEN-10 · Toneladas pendientes de surtir por CEDIS
-- Usuario: gerente.comercial. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT cd.nombre AS cedis,
       coalesce(sum(pl.toneladas - pl.toneladas_surtidas) FILTER (WHERE p.estatus IN ('abierto', 'surtido_parcial')), 0) AS pendientes
FROM erp.pedido_lineas pl
JOIN erp.pedidos p ON p.id = pl.pedido_id
JOIN erp.productos pr ON pr.id = pl.producto_id
JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
JOIN erp.clientes cl ON cl.id = p.cliente_id
JOIN erp.cedis cd ON cd.id = p.cedis_id
WHERE p.estatus <> 'cancelado'
GROUP BY 1 ORDER BY 1
