-- A-OPE-05 · Toneladas despachadas por mes este año
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('month', m.fecha), 'YYYY-MM') AS mes,
       coalesce(-sum(m.cantidad_t) FILTER (WHERE m.tipo = 'salida_venta'), 0) AS despachadas
FROM erp.inventario_movimientos m
WHERE m.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
