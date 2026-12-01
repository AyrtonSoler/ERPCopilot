-- A-PRO-06 · ¿Cuántos paros no programados llevamos este trimestre?
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT count(*) AS paros
FROM erp.paros pa
JOIN erp.lineas_produccion lpr ON lpr.id = pa.linea_produccion_id
WHERE pa.tipo = 'no_programado' AND pa.inicio::date BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
