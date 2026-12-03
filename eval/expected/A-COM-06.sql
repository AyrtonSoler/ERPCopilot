-- A-COM-06 · Gasto en compras por planta este trimestre
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT pt.nombre AS planta, sum(oc.total) AS gasto
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.fecha BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
