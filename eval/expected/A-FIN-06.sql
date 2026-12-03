-- A-FIN-06 · ¿Cuánto facturamos el trimestre anterior?
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(f.subtotal) AS facturacion
FROM erp.facturas f
WHERE f.fecha BETWEEN DATE '2026-07-01' AND DATE '2026-09-30'
