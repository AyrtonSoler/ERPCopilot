-- A-PRO-07 · Horas de paro por causa en el año
-- Usuario: jefe.produccion. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT pa.causa AS causa_paro, sum(pa.horas) AS horas
FROM erp.paros pa
JOIN erp.lineas_produccion lpr ON lpr.id = pa.linea_produccion_id
WHERE lpr.planta_id = 1 AND pa.inicio::date BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
