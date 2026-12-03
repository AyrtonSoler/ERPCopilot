-- A-COM-02 · ¿Cuántas órdenes de compra siguen abiertas?
-- Usuario: comprador. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT count(*) FILTER (WHERE oc.estatus IN ('abierta', 'parcial')) AS abiertas
FROM erp.ordenes_compra oc
JOIN erp.proveedores pv ON pv.id = oc.proveedor_id
JOIN erp.plantas pt ON pt.id = oc.planta_id
WHERE oc.estatus <> 'cancelada'
