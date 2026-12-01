-- A-FIN-01 · ¿De cuánto es la cartera vencida?
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT coalesce(sum(ca.saldo) FILTER (WHERE ca.vencida), 0) AS vencida
FROM erp.cartera ca
