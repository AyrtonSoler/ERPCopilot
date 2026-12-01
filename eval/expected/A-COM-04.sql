-- A-COM-04 · ¿A qué precio promedio por tonelada compramos chatarra este trimestre?
-- Usuario: comprador. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT coalesce(sum(oc.total) FILTER (WHERE oc.unidad = 't'), 0)
     / nullif(coalesce(sum(oc.cantidad) FILTER (WHERE oc.unidad = 't'), 0), 0) AS precio_t
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
  AND oc.categoria = 'chatarra' AND oc.fecha BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
