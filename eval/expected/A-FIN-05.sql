-- A-FIN-05 · Cobranza por mes este año
-- Usuario: analista.finanzas. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('month', pg.fecha), 'YYYY-MM') AS mes, sum(pg.monto) AS cobranza
FROM erp.pagos pg
WHERE pg.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
