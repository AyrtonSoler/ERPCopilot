-- A-FIN-08 · ¿Cómo vamos contra el presupuesto de ventas en lo que va del año?
-- Usuario: cfo. Escrito a mano sobre las tablas del ERP (no usa la capa semántica).
SELECT (SELECT sum(pl.toneladas * pl.precio_t)
        FROM erp.pedido_lineas pl
        JOIN erp.pedidos p ON p.id = pl.pedido_id
        JOIN erp.productos pr ON pr.id = pl.producto_id
        JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
        JOIN erp.clientes cl ON cl.id = p.cliente_id
        JOIN erp.cedis cd ON cd.id = p.cedis_id
        WHERE p.estatus <> 'cancelado'
          AND p.fecha BETWEEN DATE '2026-01-01' AND DATE '2026-11-30')
     / nullif((SELECT sum(pp.ventas_netas) FROM erp.presupuesto pp
               WHERE make_date(pp.anio, pp.mes, 1) BETWEEN DATE '2026-01-01' AND DATE '2026-11-30'), 0) AS cumplimiento
