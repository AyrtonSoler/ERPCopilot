-- A-OPE-08 · ¿Cuántas toneladas hemos despachado este mes?
-- Usuario: jefe.almacen. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT coalesce(-sum(m.cantidad_t) FILTER (WHERE m.tipo = 'salida_venta'), 0) AS despachadas
FROM erp.inventario_movimientos m JOIN erp.cedis cd ON cd.id = m.cedis_id
WHERE cd.clave = 'SIL' AND m.fecha BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
