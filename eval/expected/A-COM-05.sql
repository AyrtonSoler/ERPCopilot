-- A-COM-05 · Top 5 proveedores por gasto este año
-- Usuario: comprador. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT pv.razon_social AS proveedor, sum(oc.total) AS gasto
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 2 DESC LIMIT 5
