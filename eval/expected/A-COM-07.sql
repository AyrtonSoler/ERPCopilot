-- A-COM-07 · ¿Cuánto gastamos en energía el mes pasado?
-- Usuario: comprador. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(oc.total) AS gasto
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.categoria = 'energia' AND oc.fecha BETWEEN DATE '2026-10-01' AND DATE '2026-10-31'
