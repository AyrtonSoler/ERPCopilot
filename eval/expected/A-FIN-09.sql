-- A-FIN-09 · ¿Cuál es la antigüedad promedio de la cartera en días?
-- Usuario: ceo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(ca.saldo * (DATE '2026-11-30' - ca.fecha)) FILTER (WHERE ca.saldo > 0.005)
     / nullif(sum(ca.saldo) FILTER (WHERE ca.saldo > 0.005), 0) AS dias
FROM erp.cartera ca
