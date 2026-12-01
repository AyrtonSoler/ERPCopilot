-- A-COM-10 · Gasto en compras por mes en los últimos 12 meses
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('month', oc.fecha), 'YYYY-MM') AS mes, sum(oc.total) AS gasto
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.fecha BETWEEN DATE '2025-12-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
