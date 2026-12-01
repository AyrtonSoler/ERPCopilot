-- A-PRO-04 · Toneladas producidas por semana este mes
-- Usuario: jefe.produccion. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT to_char(date_trunc('week', op.semana_inicio), 'IYYY-"S"IW') AS semana,
       coalesce(sum(op.toneladas_real), 0) AS producidas
FROM erp.ordenes_produccion op
JOIN erp.plantas pt ON pt.id = op.planta_id
JOIN erp.lineas_produccion lpr ON lpr.id = op.linea_produccion_id
WHERE op.estatus <> 'programada'
  AND pt.clave = 'P1' AND op.semana_inicio BETWEEN DATE '2026-11-01' AND DATE '2026-11-30'
GROUP BY 1 ORDER BY 1
