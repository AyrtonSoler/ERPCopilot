-- A-PRO-02 · ¿Cómo va el cumplimiento del plan de mi planta este mes?
-- Usuario: jefe.produccion. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
-- Alcance del jefe de producción: planta P1.
SELECT coalesce(sum(op.toneladas_real), 0) / nullif(sum(op.toneladas_plan), 0) AS cumplimiento
FROM erp.ordenes_produccion op
JOIN erp.plantas pt ON pt.id = op.planta_id
JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
WHERE op.estatus <> 'programada'
  AND pt.clave = 'P1' AND op.semana_inicio BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
