-- A-COM-03 · Toneladas de chatarra compradas por mes este año
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('month', oc.fecha), 'YYYY-MM') AS mes,
       coalesce(sum(oc.cantidad) FILTER (WHERE oc.unidad = 't'), 0) AS toneladas
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.categoria = 'chatarra' AND oc.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
