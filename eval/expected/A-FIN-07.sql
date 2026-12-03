-- A-FIN-07 · ¿Qué 5 clientes tienen la mayor cartera vencida?
-- Usuario: analista.finanzas. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT cl.razon_social AS cliente,
       coalesce(sum(ca.saldo) FILTER (WHERE ca.vencida), 0) AS vencida
FROM erp.cartera ca JOIN erp.clientes cl ON cl.id = ca.cliente_id
GROUP BY 1 ORDER BY 2 DESC LIMIT 5
