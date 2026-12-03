-- A-PRO-10 · Toneladas planeadas contra producidas este trimestre
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT sum(op.toneladas_plan) AS plan, coalesce(sum(op.toneladas_real), 0) AS producidas
FROM erp.ordenes_produccion op
JOIN erp.plantas pt ON pt.id = op.planta_id
JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
WHERE op.estatus <> 'programada'
  AND op.semana_inicio BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
