-- A-PRO-08 · Cumplimiento del plan de producción por planta el mes pasado
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT pt.nombre AS planta, coalesce(sum(op.toneladas_real), 0) / nullif(sum(op.toneladas_plan), 0) AS cumplimiento
FROM erp.ordenes_produccion op
JOIN erp.plantas pt ON pt.id = op.planta_id
JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
WHERE op.estatus <> 'programada'
  AND op.semana_inicio BETWEEN DATE '2026-10-01' AND DATE '2026-10-31'
GROUP BY 1 ORDER BY 1
