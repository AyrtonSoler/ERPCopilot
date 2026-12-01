-- A-PRO-09 · ¿Cuánto produjo el laminador de alambrón este trimestre?
-- Usuario: coo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT coalesce(sum(op.toneladas_real), 0) AS producidas
FROM erp.ordenes_produccion op
JOIN erp.plantas pt ON pt.id = op.planta_id
JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
WHERE op.estatus <> 'programada'
  AND lpr.clave = 'LAL' AND op.semana_inicio BETWEEN DATE '2026-10-01' AND DATE '2026-11-30'
