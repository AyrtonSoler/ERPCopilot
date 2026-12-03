-- A-OPE-07 · Entradas de inventario por CEDIS el mes anterior
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT cd.nombre AS cedis,
       coalesce(sum(m.cantidad_t) FILTER (WHERE m.cantidad_t > 0), 0) AS entradas
FROM erp.inventario_movimientos m JOIN erp.cedis cd ON cd.id = m.cedis_id
WHERE m.fecha BETWEEN DATE '2026-10-01' AND DATE '2026-10-31'
GROUP BY 1 ORDER BY 1
