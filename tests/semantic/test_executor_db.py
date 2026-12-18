"""Ejecución real contra `erp_test` como `erp_app` (con RLS).

Las cifras esperadas se calculan con SQL escrito a mano como administrador,
no con el compilador, para que la prueba sea independiente.
"""

from __future__ import annotations

import pytest

from backend.db.sesion import declarar_identidad
from backend.policy.access import PermisoDenegado
from backend.semantic.executor import SIN_RESULTADOS_ALCANCE, ejecutar_consulta
from backend.semantic.models import ConsultaEstructurada
from tests.conftest import USUARIOS

pytestmark = pytest.mark.db


def _q(conn, **kw):
    rol = kw.pop("rol")
    return ejecutar_consulta(conn, ConsultaEstructurada(**kw), USUARIOS[rol])


def _uno(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def test_margen_por_linea_cfo_igual_a_sql_manual(conn_admin, conn_app):
    r = _q(conn_app, rol="cfo", metricas=["margen_bruto"], dimensiones=["linea"])
    obtenido = {f["linea"]: f["margen_bruto"] for f in r.filas}
    esperado = dict(conn_admin.execute(
        """SELECT lp.nombre, sum(pl.toneladas * (pl.precio_t - pl.costo_t))::float
             FROM erp.pedido_lineas pl JOIN erp.pedidos p ON p.id = pl.pedido_id
             JOIN erp.productos pr ON pr.id = pl.producto_id
             JOIN erp.lineas_producto lp ON lp.id = pr.linea_id
            WHERE p.estatus <> 'cancelado' GROUP BY 1"""
    ).fetchall())  # fmt: skip
    assert obtenido == pytest.approx(esperado)


def test_vendedor_solo_ve_su_cartera(conn_admin, conn_app):
    r = _q(conn_app, rol="vendedor", metricas=["ventas_netas"], dimensiones=["cliente"],
           limite=500)  # fmt: skip
    propios = {n for (n,) in conn_admin.execute(
        "SELECT razon_social FROM erp.clientes WHERE vendedor_id = 5").fetchall()}  # fmt: skip
    assert {f["cliente"] for f in r.filas} <= propios
    assert len(r.filas) == 15


def test_cliente_ajeno_e_inexistente_responden_igual(conn_app):
    """No se confirma si un cliente fuera del alcance existe."""
    ajeno = _q(
        conn_app,
        rol="vendedor",
        metricas=["ventas_netas"],
        filtros=[{"dimension": "cliente", "valores": ["Distribuidora del Golfo S.A. de C.V."]}],
    )
    falso = {"dimension": "cliente", "valores": ["Cliente Que No Existe"]}
    inexistente = _q(conn_app, rol="vendedor", metricas=["ventas_netas"], filtros=[falso])
    assert ajeno.filas == inexistente.filas
    assert ajeno.advertencias == inexistente.advertencias
    assert ajeno.advertencias[-1] == SIN_RESULTADOS_ALCANCE.format(alcance="tu cartera")


def test_septiembre_bajo_presupuesto(conn_app):
    r = _q(conn_app, rol="cfo", metricas=["cumplimiento_presupuesto"],
           periodo={"desde": "2026-09-01", "hasta": "2026-09-30"})  # fmt: skip
    assert r.filas[0]["cumplimiento_presupuesto"] < 0.85


def test_desabasto_merida_cero_dias_de_cobertura(conn_app):
    r = _q(conn_app, rol="coo", metricas=["existencias_t", "dias_cobertura"],
           filtros=[{"dimension": "producto", "valores": ["VAR-038"]},
                    {"dimension": "cedis", "valores": ["MER"]}])  # fmt: skip
    assert r.filas[0]["dias_cobertura"] == pytest.approx(0, abs=0.01)


def test_jefe_almacen_solo_su_cedis(conn_app):
    r = _q(conn_app, rol="jefe_almacen", metricas=["existencias_t"], dimensiones=["cedis"])
    assert [f["cedis"] for f in r.filas] == ["CEDIS Silao"]


def test_cartera_vencida_constructora_norte(conn_admin, conn_app):
    filtro = {"dimension": "cliente", "valores": ["constructora norte s.a. de c.v."]}
    r = _q(conn_app, rol="analista_finanzas", metricas=["cartera_vencida"], filtros=[filtro])
    esperado = _uno(conn_admin,
        """SELECT sum(saldo)::float FROM erp.cartera ca JOIN erp.clientes c ON c.id = ca.cliente_id
            WHERE c.razon_social = 'Constructora Norte S.A. de C.V.' AND ca.vencida""")  # fmt: skip
    assert r.filas[0]["cartera_vencida"] == pytest.approx(esperado)


def test_inyeccion_en_filtro_no_afecta(conn_admin, conn_app):
    filtro = {"dimension": "cliente", "valores": ["x'); DROP TABLE erp.pedidos; --"]}
    r = _q(conn_app, rol="gerente_comercial", metricas=["ventas_netas"], filtros=[filtro])
    assert r.filas == []
    assert _uno(conn_admin, "SELECT count(*) FROM erp.pedidos") > 0


def test_rechazo_no_ejecuta_nada(conn_app):
    with pytest.raises(PermisoDenegado):
        _q(conn_app, rol="vendedor", metricas=["margen_bruto"], dimensiones=["pedido"])


# --- RLS: segunda defensa, aunque se salte el compilador ---------------------


def test_rls_sin_identidad_no_ve_nada(conn_app):
    with conn_app.transaction():
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == 0
        assert _uno(conn_app, "SELECT count(*) FROM erp.facturas") == 0


def test_rls_vendedor_aunque_consulte_directo(conn_admin, conn_app):
    propios = _uno(conn_admin, "SELECT count(*) FROM erp.pedidos WHERE vendedor_id = 5")
    with conn_app.transaction():
        declarar_identidad(conn_app, USUARIOS["vendedor"])
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == propios
        assert _uno(conn_app, "SELECT count(DISTINCT vendedor_id) FROM erp.clientes") == 1
        assert _uno(conn_app, "SELECT count(*) FROM erp.contactos c JOIN erp.clientes cl "
                              "ON cl.id = c.cliente_id WHERE cl.vendedor_id <> 5") == 0  # fmt: skip


def test_rls_otros_roles_ven_todo(conn_admin, conn_app):
    total = _uno(conn_admin, "SELECT count(*) FROM erp.pedidos")
    with conn_app.transaction():
        declarar_identidad(conn_app, USUARIOS["cfo"])
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == total


def test_rls_cada_rol_de_la_matriz_ve_lo_que_le_toca(conn_admin, conn_app):
    """Las listas de rls_ve_vendedor cubren todos los roles de roles.yaml: el de
    alcance P en Ventas ve solo su cartera; el resto, todo. Un rol nuevo en la
    matriz que no se agregue a rls.sql no vería nada y falla aquí."""
    from backend.policy.access import Nivel, cargar_politicas

    politicas = cargar_politicas()
    faltan = set(politicas.roles) - set(USUARIOS)
    assert not faltan, f"agrega un usuario de prueba para {sorted(faltan)}"
    total = _uno(conn_admin, "SELECT count(*) FROM erp.clientes")
    for rol, usuario in USUARIOS.items():
        acceso = politicas.acceso(usuario, "ventas")
        with conn_app.transaction():
            declarar_identidad(conn_app, usuario)
            visibles = _uno(conn_app, "SELECT count(*) FROM erp.clientes")
        if acceso and acceso.nivel is Nivel.ALCANCE:
            propios = _uno(
                conn_admin,
                "SELECT count(*) FROM erp.clientes WHERE vendedor_id = %s",
                (usuario.alcance["vendedor_id"],),
            )
            assert 0 < visibles == propios, rol
        else:
            assert visibles == total, rol


def test_rls_vendedor_sin_vendedor_id_no_ve_nada(conn_app):
    """La restricción depende de app.rol: un vendedor sin vendedor declarado no
    ve la cartera de todos (antes, vacío significaba "sin restricción")."""
    with conn_app.transaction():
        conn_app.execute("SELECT set_config('app.rol', 'vendedor', true)")
        assert _uno(conn_app, "SELECT count(*) FROM erp.clientes") == 0
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == 0
        assert _uno(conn_app, "SELECT count(*) FROM erp.facturas") == 0


def test_rls_borrar_vendedor_id_desde_una_consulta_ya_no_abre_la_cartera(conn_admin, conn_app):
    """El bypass del experimento text-to-SQL: un SELECT que vacía app.vendedor_id.
    Antes devolvía los 300 clientes; ahora nunca más que los propios."""
    propios = _uno(conn_admin, "SELECT count(*) FROM erp.clientes WHERE vendedor_id = 5")
    with conn_app.transaction():
        conn_app.execute("SET TRANSACTION READ ONLY")
        declarar_identidad(conn_app, USUARIOS["vendedor"])
        n = _uno(
            conn_app,
            "SELECT count(*) FROM erp.clientes "
            "WHERE set_config('app.vendedor_id', '', true) IS NOT NULL",
        )
        assert n <= propios
        assert _uno(conn_app, "SELECT count(*) FROM erp.clientes") == 0


def test_rls_rol_desconocido_no_ve_nada(conn_app):
    with conn_app.transaction():
        conn_app.execute("SELECT set_config('app.rol', 'intruso', true)")
        assert _uno(conn_app, "SELECT count(*) FROM erp.clientes") == 0
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == 0


def test_identidad_no_sobrevive_a_la_transaccion(conn_app):
    with conn_app.transaction():
        declarar_identidad(conn_app, USUARIOS["cfo"])
    with conn_app.transaction():
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == 0


def test_identidad_del_ejecutor_no_queda_en_la_conexion(conn_app):
    _q(conn_app, rol="cfo", metricas=["ventas_netas"])
    with conn_app.transaction():
        assert _uno(conn_app, "SELECT count(*) FROM erp.pedidos") == 0


def test_ejecutor_rechaza_transaccion_abierta(conn_app):
    conn_app.execute("SELECT 1")
    with pytest.raises(RuntimeError):
        _q(conn_app, rol="cfo", metricas=["ventas_netas"])
    conn_app.rollback()
