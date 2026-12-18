-- =============================================================================
-- Seguridad a nivel de fila (RLS): segunda defensa detrás del compilador.
--
-- La aplicación se conecta como `erp_app` (sin privilegios de superusuario,
-- así que RLS sí aplica) y, en cada transacción, declara la identidad con:
--   set_config('app.rol', <rol>, true)
--   set_config('app.usuario_id', <id>, true)
--   set_config('app.vendedor_id', <id o ''>, true)   -- solo si el rol es de alcance P
--
-- Falla cerrada: sin `app.rol` (o con un rol desconocido) no se ve ninguna fila
-- de las tablas protegidas, y un vendedor sin `app.vendedor_id` tampoco.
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
-- La bitácora es de solo agregar: la aplicación inserta pero no modifica ni borra.
GRANT INSERT ON erp.auditoria TO erp_app;
-- Escrituras del ERP: solo las hace backend/tools/aprobacion.py tras la aprobación.
GRANT INSERT, UPDATE ON erp.transacciones_pendientes, erp.pedidos,
    erp.pedido_lineas, erp.pagos, erp.facturas, erp.inventario_movimientos TO erp_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA erp TO erp_app;
GRANT EXECUTE ON FUNCTION erp.fecha_corte() TO erp_app;

-- Las vistas se evalúan con los permisos de quien consulta, para que RLS aplique.
ALTER VIEW erp.cartera SET (security_invoker = true);
ALTER VIEW erp.existencias SET (security_invoker = true);

-- ¿El rol declarado ve las filas de este vendedor?
--
-- La restricción se decide por `app.rol`, no por si `app.vendedor_id` viene
-- vacío: un rol con alcance P en Ventas (hoy solo `vendedor`) sin vendedor
-- declarado no ve nada, y un rol que no está en la matriz tampoco. Así, borrar
-- `app.vendedor_id` (p. ej. con `set_config` desde una consulta) ya no abre la
-- cartera de todos. Es defensa en profundidad, no una frontera: quien puede
-- llamar a `set_config` también puede cambiar `app.rol`, por eso el modelo nunca
-- escribe SQL (lo compila backend/semantic/).
--
-- Las listas deben coincidir con backend/policy/roles.yaml (alcance P en
-- `ventas` contra el resto); tests/semantic/test_executor_db.py lo comprueba.
CREATE FUNCTION erp.rls_ve_vendedor(vendedor integer) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT CASE
        WHEN current_setting('app.rol', true) = 'vendedor' THEN
            coalesce(vendedor = nullif(current_setting('app.vendedor_id', true), '')::integer,
                     false)
        WHEN current_setting('app.rol', true) IN (
            'ceo', 'cfo', 'coo', 'gerente_comercial', 'jefe_almacen',
            'analista_finanzas', 'jefe_produccion', 'comprador') THEN true
        ELSE false
    END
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

-- Cada usuario ve y resuelve solo sus propias transacciones propuestas.
ALTER TABLE erp.transacciones_pendientes ENABLE ROW LEVEL SECURITY;
CREATE POLICY propias_transacciones ON erp.transacciones_pendientes
    USING (usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer)
    WITH CHECK (usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer);

-- Tablero personal: cada usuario ve, agrega y quita solo sus propias gráficas.
GRANT INSERT, DELETE ON erp.tablero_personal TO erp_app;
ALTER TABLE erp.tablero_personal ENABLE ROW LEVEL SECURITY;
CREATE POLICY propio_tablero ON erp.tablero_personal
    USING (usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer)
    WITH CHECK (usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer);

-- Folio del siguiente pedido (PV-AAAA-NNNNNN). Corre con los permisos del dueño
-- porque, con RLS, un vendedor solo ve sus pedidos y calcularía un folio
-- repetido. Solo devuelve el consecutivo; el candado evita folios duplicados
-- entre aprobaciones simultáneas.
CREATE FUNCTION erp.siguiente_folio_pedido(fecha date) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = erp, pg_temp AS $$
DECLARE
    prefijo text := 'PV-' || extract(year FROM fecha)::int || '-';
    n integer;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('erp.folio_pedido'));
    SELECT coalesce(max(substr(folio, length(prefijo) + 1)::integer), 0) + 1 INTO n
      FROM erp.pedidos WHERE folio LIKE prefijo || '%';
    RETURN prefijo || lpad(n::text, 6, '0');
END
$$;
REVOKE ALL ON FUNCTION erp.siguiente_folio_pedido(date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION erp.siguiente_folio_pedido(date) TO erp_app;

-- Gasto en modelos del usuario de la sesión en el día: presupuesto diario de
-- /chat (backend/app/limites.py). SECURITY DEFINER porque erp_app no puede leer
-- la bitácora; solo devuelve el total del usuario declarado en app.usuario_id,
-- nunca filas ni el gasto de otros.
CREATE OR REPLACE FUNCTION erp.gasto_llm_hoy() RETURNS numeric
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = erp, pg_temp AS $$
    SELECT coalesce(sum((detalle -> 'uso' ->> 'costo_usd')::numeric), 0)
      FROM erp.auditoria
     WHERE tipo_evento = 'turno'
       AND usuario_id = nullif(current_setting('app.usuario_id', true), '')::integer
       AND ts >= date_trunc('day', now())
$$;
REVOKE ALL ON FUNCTION erp.gasto_llm_hoy() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION erp.gasto_llm_hoy() TO erp_app;
