-- A-PRO-03 · ¿Cuáles son las 3 líneas con más horas de paro este trimestre?
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT lpr.nombre AS linea_produccion, sum(pa.horas) AS horas
FROM erp.paros pa
JOIN erp.lineas_produccion lpr ON lpr.id = pa.linea_produccion_id
WHERE pa.inicio::date BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 2 DESC LIMIT 3
