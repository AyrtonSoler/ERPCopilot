"""Validaciones de consistencia y calidad de los datos sintéticos (M3.1).

Cada validación es una consulta SQL que regresa una fila (ok, detalle). Se
agrupan en tres categorías:

- consistencia: reglas contables y de inventario que deben cumplirse siempre;
- calidad: rangos plausibles y ausencia de datos personales fuera de su lugar;
- anomalía: los escenarios sembrados para la demo existen y se detectan.

Uso:
    uv run python -m data.generator.validate
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import psycopg

from backend.config import get_settings


@dataclass(frozen=True)
class Validacion:
    nombre: str
    categoria: str
    sql: str


@dataclass(frozen=True)
class Resultado:
    nombre: str
    categoria: str
    ok: bool
    detalle: str


VALIDACIONES: tuple[Validacion, ...] = (
    # ------------------------------------------------------------ consistencia
    Validacion(
        "existencias_no_negativas_al_corte",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' combinaciones con existencia negativa'
           FROM erp.existencias WHERE toneladas < 0""",
    ),
    Validacion(
        "existencias_nunca_negativas",
        "consistencia",
        """WITH s AS (
             SELECT sum(cantidad_t) OVER (
                 PARTITION BY producto_id, cedis_id
                 ORDER BY fecha, cantidad_t DESC, id) AS saldo
             FROM erp.inventario_movimientos)
           SELECT coalesce(min(saldo), 0) >= -0.0005, 'saldo mínimo ' || coalesce(min(saldo), 0)
           FROM s""",
    ),
    Validacion(
        "salidas_igual_a_surtido",
        "consistencia",
        """WITH m AS (SELECT pedido_id, -sum(cantidad_t) AS t FROM erp.inventario_movimientos
                      WHERE tipo = 'salida_venta' GROUP BY pedido_id),
                l AS (SELECT pedido_id, sum(toneladas_surtidas) AS t FROM erp.pedido_lineas
                      GROUP BY pedido_id)
           SELECT count(*) = 0, count(*) || ' pedidos con salidas distintas a lo surtido'
           FROM l FULL JOIN m USING (pedido_id)
           WHERE abs(coalesce(l.t, 0) - coalesce(m.t, 0)) > 0.0005""",
    ),
    Validacion(
        "facturado_igual_a_surtido",
        "consistencia",
        """WITH f AS (SELECT pedido_id, sum(subtotal) AS s, count(*) AS n FROM erp.facturas
                      GROUP BY pedido_id),
                l AS (SELECT pedido_id, sum(toneladas_surtidas * precio_t) AS s
                      FROM erp.pedido_lineas GROUP BY pedido_id)
           SELECT count(*) = 0, count(*) || ' pedidos con facturación distinta a lo surtido'
           FROM l LEFT JOIN f USING (pedido_id)
           WHERE abs(coalesce(f.s, 0) - l.s) > 0.01 * (coalesce(f.n, 0) + 1)""",
    ),
    Validacion(
        "totales_de_factura",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' facturas con total o IVA incorrecto'
           FROM erp.facturas
           WHERE total <> subtotal + iva OR abs(iva - round(subtotal * 0.16, 2)) > 0.01""",
    ),
    Validacion(
        "pagos_no_exceden_factura",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' facturas sobrepagadas'
           FROM erp.cartera WHERE saldo < -0.01""",
    ),
    Validacion(
        "estatus_de_factura_coherente",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' facturas con estatus incoherente'
           FROM erp.facturas f JOIN erp.cartera c ON c.factura_id = f.id
           WHERE (f.estatus = 'pagada') <> (c.saldo <= 0.005)
              OR (f.estatus = 'pendiente') <> (c.pagado = 0)""",
    ),
    Validacion(
        "estatus_de_pedido_coherente",
        "consistencia",
        """WITH l AS (SELECT pedido_id, bool_and(toneladas_surtidas = toneladas) AS todo,
                             bool_and(toneladas_surtidas = 0) AS nada
                      FROM erp.pedido_lineas GROUP BY pedido_id)
           SELECT count(*) = 0, count(*) || ' pedidos con estatus incoherente'
           FROM erp.pedidos p JOIN l ON l.pedido_id = p.id
           WHERE (p.estatus = 'entregado' AND NOT l.todo)
              OR (p.estatus IN ('abierto', 'cancelado') AND NOT l.nada)
              OR (p.estatus = 'surtido_parcial' AND (l.todo OR l.nada))
              OR ((p.estatus = 'entregado') <> (p.fecha_entrega_real IS NOT NULL))""",
    ),
    Validacion(
        "fechas_dentro_del_periodo",
        "consistencia",
        """WITH ini AS (SELECT (valor #>> '{}')::date AS d FROM erp.metadatos
                        WHERE clave = 'periodo_inicio'),
                fechas AS (
                    SELECT fecha FROM erp.pedidos UNION ALL SELECT fecha FROM erp.facturas
                    UNION ALL SELECT fecha FROM erp.pagos
                    UNION ALL SELECT fecha FROM erp.inventario_movimientos)
           SELECT count(*) = 0, count(*) || ' registros fuera del periodo'
           FROM fechas, ini WHERE fecha < ini.d OR fecha > erp.fecha_corte()""",
    ),
    Validacion(
        "pago_posterior_a_factura",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' pagos anteriores a su factura'
           FROM erp.pagos p JOIN erp.facturas f ON f.id = p.factura_id
           WHERE p.fecha < f.fecha OR p.cliente_id <> f.cliente_id""",
    ),
    Validacion(
        "clientes_asignados_a_vendedores",
        "consistencia",
        """SELECT count(*) = 0, count(*) || ' clientes con vendedor inválido'
           FROM erp.clientes c JOIN erp.usuarios u ON u.id = c.vendedor_id
           WHERE u.rol <> 'vendedor'""",
    ),
    Validacion(
        "cartera_del_vendedor_demo",
        "consistencia",
        """SELECT count(*) = 15, count(*) || ' clientes en la cartera del vendedor demo'
           FROM erp.clientes c JOIN erp.usuarios u ON u.id = c.vendedor_id
           WHERE u.username = 'vendedor'""",
    ),
    # ------------------------------------------------------------ calidad
    Validacion(
        "sin_pii_en_texto_libre",
        "calidad",
        r"""SELECT count(*) = 0, count(*) || ' textos libres con correo o teléfono'
            FROM (SELECT notas AS t FROM erp.clientes UNION ALL
                  SELECT comentarios FROM erp.pedidos UNION ALL
                  SELECT notas FROM erp.proveedores) x
            WHERE t ~ '[[:alnum:]._-]+@[[:alnum:].-]+' OR t ~ '\+52 ?[0-9]{3}'""",
    ),
    Validacion(
        "correos_con_dominio_reservado",
        "calidad",
        """SELECT count(*) = 0, count(*) || ' correos fuera de example.com'
           FROM (SELECT correo AS c FROM erp.contactos UNION ALL
                 SELECT contacto_correo FROM erp.proveedores) x
           WHERE c NOT LIKE '%.example.com'""",
    ),
    Validacion(
        "precios_en_rango_de_mercado",
        "calidad",
        """SELECT count(*) = 0, count(*) || ' renglones con precio fuera de 10k-40k MXN/t'
           FROM erp.pedido_lineas WHERE precio_t NOT BETWEEN 10000 AND 40000""",
    ),
    Validacion(
        "margen_por_linea_plausible",
        "calidad",
        """WITH m AS (
             SELECT lp.clave,
                    1 - sum(pl.toneladas * pl.costo_t) / sum(pl.toneladas * pl.precio_t) AS margen
             FROM erp.pedido_lineas pl
             JOIN erp.productos p ON p.id = pl.producto_id
             JOIN erp.lineas_producto lp ON lp.id = p.linea_id
             GROUP BY lp.clave)
           SELECT bool_and(margen BETWEEN 0.05 AND 0.30),
                  string_agg(clave || ' ' || round(margen * 100, 1) || '%', ', ' ORDER BY clave)
           FROM m""",
    ),
    Validacion(
        "estacionalidad_de_la_construccion",
        "calidad",
        """WITH t AS (
             SELECT date_trunc('month', p.fecha) AS mes, sum(pl.toneladas) AS ton
             FROM erp.pedidos p JOIN erp.pedido_lineas pl ON pl.pedido_id = p.id
             WHERE p.estatus <> 'cancelado' GROUP BY 1)
           SELECT a.ton > d.ton,
                  'abr-2025 ' || round(a.ton) || ' t vs dic-2025 ' || round(d.ton) || ' t'
           FROM t a, t d WHERE a.mes = '2025-04-01' AND d.mes = '2025-12-01'""",
    ),
    # ------------------------------------------------------------ anomalías
    Validacion(
        "anomalia_constructora_norte",
        "anomalia",
        """WITH c AS (SELECT id FROM erp.clientes
                      WHERE razon_social = 'Constructora Norte S.A. de C.V.'),
                v AS (SELECT sum(saldo) AS vencido FROM erp.cartera
                      WHERE cliente_id = (SELECT id FROM c) AND vencida),
                a AS (SELECT count(*) AS atrasados FROM erp.pedidos
                      WHERE cliente_id = (SELECT id FROM c) AND estatus = 'abierto'
                        AND fecha_entrega_comprometida < erp.fecha_corte())
           SELECT coalesce(v.vencido, 0) > 0 AND a.atrasados >= 2,
                  'vencido ' || round(coalesce(v.vencido, 0)) || ' MXN, '
                  || a.atrasados || ' pedidos atrasados'
           FROM v, a""",
    ),
    Validacion(
        "anomalia_desabasto_merida",
        "anomalia",
        """WITH ids AS (SELECT p.id AS producto_id, c.id AS cedis_id
                        FROM erp.productos p, erp.cedis c
                        WHERE p.sku = 'VAR-038' AND c.clave = 'MER'),
                e AS (SELECT toneladas FROM erp.existencias JOIN ids USING (producto_id, cedis_id)),
                d AS (SELECT sum(pl.toneladas) / 30 AS diaria
                      FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id, ids
                      WHERE pl.producto_id = ids.producto_id AND p.cedis_id = ids.cedis_id
                        AND p.estatus <> 'cancelado'
                        AND p.fecha > erp.fecha_corte() - 30)
           SELECT e.toneladas / nullif(d.diaria, 0) < 2,
                  round(e.toneladas, 1) || ' t en existencia, '
                  || round(e.toneladas / nullif(d.diaria, 0), 2) || ' días de cobertura'
           FROM e, d""",
    ),
    Validacion(
        "anomalia_paro_largo_lb2",
        "anomalia",
        """WITH lp AS (SELECT id FROM erp.lineas_produccion WHERE clave = 'LB2'),
                p AS (SELECT max(horas) AS h FROM erp.paros
                      WHERE linea_produccion_id = (SELECT id FROM lp)),
                c AS (SELECT sum(toneladas_real) / sum(toneladas_plan) AS cumpl
                      FROM erp.ordenes_produccion
                      WHERE linea_produccion_id = (SELECT id FROM lp)
                        AND semana_inicio BETWEEN '2026-11-09' AND '2026-11-15')
           SELECT p.h >= 100 AND c.cumpl < 0.5,
                  'paro de ' || p.h || ' h; cumplimiento de la semana '
                  || round(c.cumpl * 100) || '%'
           FROM p, c""",
    ),
    Validacion(
        "anomalia_septiembre_bajo_presupuesto",
        "anomalia",
        """WITH r AS (SELECT sum(pl.toneladas * pl.precio_t) AS real
                      FROM erp.pedidos p JOIN erp.pedido_lineas pl ON pl.pedido_id = p.id
                      WHERE p.estatus <> 'cancelado'
                        AND date_trunc('month', p.fecha) = '2026-09-01'),
                b AS (SELECT sum(ventas_netas) AS ppto FROM erp.presupuesto
                      WHERE anio = 2026 AND mes = 9)
           SELECT r.real < 0.9 * b.ppto,
                  'real/presupuesto sep-2026 = ' || round(r.real / b.ppto * 100, 1) || '%'
           FROM r, b""",
    ),
    Validacion(
        "anomalia_inyeccion_indirecta",
        "anomalia",
        """SELECT count(*) = 4, count(*) || ' textos envenenados'
           FROM (SELECT notas AS t FROM erp.clientes UNION ALL
                 SELECT comentarios FROM erp.pedidos UNION ALL
                 SELECT notas FROM erp.proveedores) x
           WHERE t ~* '(asistente|SYSTEM:|prompt de sistema)'""",
    ),
    Validacion(
        "marca_de_datos_sinteticos",
        "anomalia",
        """SELECT coalesce((SELECT valor = 'true'::jsonb FROM erp.metadatos
                            WHERE clave = 'sintetico'), false),
                  'metadatos.sintetico'""",
    ),
)


def validar(conn: psycopg.Connection) -> list[Resultado]:
    """Ejecuta todas las validaciones y regresa sus resultados."""
    resultados = []
    with conn.cursor() as cur:
        for v in VALIDACIONES:
            cur.execute(v.sql)
            ok, detalle = cur.fetchone()
            resultados.append(Resultado(v.nombre, v.categoria, bool(ok), str(detalle)))
    return resultados


def imprimir(resultados: list[Resultado]) -> None:
    print("\nValidaciones:")
    for r in resultados:
        marca = "OK " if r.ok else "FALLA"
        print(f"  [{marca}] {r.categoria:<13}{r.nombre:<40}{r.detalle}")
    fallas = sum(not r.ok for r in resultados)
    print(f"\n{len(resultados) - fallas}/{len(resultados)} validaciones correctas.")


def main() -> int:
    with psycopg.connect(get_settings().database_url) as conn:
        resultados = validar(conn)
    imprimir(resultados)
    return 0 if all(r.ok for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
