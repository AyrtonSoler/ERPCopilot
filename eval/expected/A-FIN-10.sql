-- A-FIN-10 · ¿Qué porcentaje de la cartera está vencida en cada CEDIS?
-- Usuario: analista.finanzas. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT cd.nombre AS cedis,
       coalesce(sum(ca.saldo) FILTER (WHERE ca.vencida), 0)
       / nullif(coalesce(sum(ca.saldo) FILTER (WHERE ca.saldo > 0.005), 0), 0) AS pct
FROM erp.cartera ca JOIN erp.clientes cl ON cl.id = ca.cliente_id
JOIN erp.cedis cd ON cd.id = cl.cedis_id
GROUP BY 1 ORDER BY 1
