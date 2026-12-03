-- A-FIN-02 · Desglosa la cartera vencida por antigüedad
-- Usuario: analista.finanzas. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT CASE WHEN NOT ca.vencida THEN 'al corriente'
            WHEN ca.dias_vencida <= 30 THEN '1-30 días'
            WHEN ca.dias_vencida <= 60 THEN '31-60 días'
            WHEN ca.dias_vencida <= 90 THEN '61-90 días'
            ELSE 'más de 90 días' END AS antiguedad,
       coalesce(sum(ca.saldo) FILTER (WHERE ca.vencida), 0) AS vencida
FROM erp.cartera ca
GROUP BY 1 ORDER BY 1
