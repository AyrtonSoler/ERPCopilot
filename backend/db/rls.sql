-- =============================================================================
-- Seguridad a nivel de fila (RLS): segunda defensa detrás del compilador.
--
-- La aplicación se conecta como `erp_app` (sin privilegios de superusuario,
-- así que RLS sí aplica) y, en cada transacción, declara la identidad con:
--   set_config('app.rol', <rol>, true)
--   set_config('app.usuario_id', <id>, true)
--   set_config('app.vendedor_id', <id o ''>, true)   -- solo si el rol es de alcance P
--
-- Falla cerrada: sin `app.rol` no se ve ninguna fila de las tablas protegidas.
-- Se aplica después de schema.sql (lo hace data/generator/seed.py).
-- =============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'erp_app') THEN
        -- Contraseña de demo; en un despliegue real viene de un gestor de secretos.
        CREATE ROLE erp_app LOGIN PASSWORD 'erp_app';
    END IF;
END
$$;

GRANT USAGE ON SCHEMA erp TO erp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA erp TO erp_app;
GRANT INSERT, UPDATE ON erp.auditoria, erp.transacciones_pendientes, erp.pedidos,
    erp.pedido_lineas, erp.pagos, erp.facturas, erp.inventario_movimientos TO erp_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA erp TO erp_app;
GRANT EXECUTE ON FUNCTION erp.fecha_corte() TO erp_app;

-- Las vistas se evalúan con los permisos de quien consulta, para que RLS aplique.
ALTER VIEW erp.cartera SET (security_invoker = true);
ALTER VIEW erp.existencias SET (security_invoker = true);

-- ¿Hay identidad declarada y, si es vendedor con alcance P, coincide el vendedor?
CREATE FUNCTION erp.rls_ve_vendedor(vendedor integer) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.rol', true), '') IS NOT NULL
       AND (nullif(current_setting('app.vendedor_id', true), '') IS NULL
            OR vendedor = nullif(current_setting('app.vendedor_id', true), '')::integer)
$$;
GRANT EXECUTE ON FUNCTION erp.rls_ve_vendedor(integer) TO erp_app;

ALTER TABLE erp.clientes ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_clientes ON erp.clientes
    USING (erp.rls_ve_vendedor(vendedor_id));

ALTER TABLE erp.pedidos ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_pedidos ON erp.pedidos
    USING (erp.rls_ve_vendedor(vendedor_id))
    WITH CHECK (erp.rls_ve_vendedor(vendedor_id));

-- Las tablas hijas heredan el alcance a través de su padre (que también tiene RLS).
ALTER TABLE erp.pedido_lineas ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_pedido_lineas ON erp.pedido_lineas
    USING (EXISTS (SELECT 1 FROM erp.pedidos p WHERE p.id = pedido_id));

ALTER TABLE erp.contactos ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_contactos ON erp.contactos
    USING (EXISTS (SELECT 1 FROM erp.clientes c WHERE c.id = cliente_id));

ALTER TABLE erp.facturas ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_facturas ON erp.facturas
    USING (EXISTS (SELECT 1 FROM erp.clientes c WHERE c.id = cliente_id));

ALTER TABLE erp.pagos ENABLE ROW LEVEL SECURITY;
CREATE POLICY alcance_pagos ON erp.pagos
    USING (EXISTS (SELECT 1 FROM erp.clientes c WHERE c.id = cliente_id));
