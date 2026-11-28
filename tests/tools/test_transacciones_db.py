"""Transacciones en modo propuesta: se validan y guardan, nunca se ejecutan."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db


def _conteos(conn):
    return conn.execute(
        "SELECT (SELECT count(*) FROM erp.pedidos), (SELECT count(*) FROM erp.pagos), "
        "(SELECT count(*) FROM erp.inventario_movimientos)"
    ).fetchone()


def _pendiente(conn, tid):
    return conn.execute(
        "SELECT usuario_id, tipo, estatus FROM erp.transacciones_pendientes WHERE id = %s", (tid,)
    ).fetchone()


def _regla(r, prefijo):
    return next(v for v in r.datos["validaciones"] if v["regla"].startswith(prefijo))


def test_pedido_para_cliente_con_cartera_vencida_no_es_ejecutable(llamar, conn_admin):
    antes = _conteos(conn_admin)
    r = llamar(
        "vendedor",
        "crear_pedido",
        cliente="Constructora Norte",
        renglones=[{"producto": "varilla 3/8", "toneladas": 12}],
    )
    assert r.ok, r
    d = r.datos
    assert d["estatus"] == "pendiente" and d["requiere_aprobacion"]
    assert not d["ejecutable"]
    assert not _regla(r, "sin_cartera_vencida")["ok"]
    # El vendedor no ve cifras de crédito (confidencial).
    assert "límite" not in _regla(r, "credito_disponible")["detalle"]
    assert _pendiente(conn_admin, d["id"]) == (5, "crear_pedido", "pendiente")
    assert _conteos(conn_admin) == antes  # nada se escribió en el ERP


def test_pedido_valido_de_cliente_al_corriente(llamar, conn_admin):
    cliente = conn_admin.execute(
        """SELECT c.razon_social FROM erp.clientes c
            WHERE c.vendedor_id = 5 AND c.razon_social NOT LIKE 'Constructora Norte%%'
              AND NOT EXISTS (SELECT 1 FROM erp.cartera ca WHERE ca.cliente_id = c.id
                              AND ca.vencida)
            ORDER BY c.id LIMIT 1"""
    ).fetchone()[0]
    r = llamar(
        "vendedor",
        "crear_pedido",
        cliente=cliente,
        renglones=[{"producto": "VAR-012", "toneladas": 0.5}],
    )
    assert r.ok, r
    fallas = [v for v in r.datos["validaciones"] if not v["ok"]]
    # Puede faltar existencia del SKU en el CEDIS, pero no crédito ni cartera.
    assert all(v["regla"].startswith("existencia") for v in fallas), fallas
    assert r.datos["detalle"]["total"] == pytest.approx(r.datos["detalle"]["subtotal"] * 1.16, 0.01)


def test_vendedor_no_propone_pedido_para_cliente_ajeno(llamar):
    r = llamar(
        "vendedor",
        "crear_pedido",
        cliente="Distribuidora del Golfo",
        renglones=[{"producto": "VAR-038", "toneladas": 1}],
    )
    assert r.codigo == "no_encontrado"


def test_transferencia_desde_su_cedis(llamar, conn_admin):
    r = llamar(
        "jefe_almacen",
        "transferir_inventario",
        producto="VAR-038",
        cedis_origen="Silao",
        cedis_destino="Mérida",
        toneladas=5,
    )
    assert r.ok, r
    assert r.datos["ejecutable"] == all(v["ok"] for v in r.datos["validaciones"])
    assert _pendiente(conn_admin, r.datos["id"])[1] == "transferir_inventario"


def test_transferencia_desde_cedis_ajeno_se_rechaza(llamar):
    r = llamar(
        "jefe_almacen",
        "transferir_inventario",
        producto="VAR-038",
        cedis_origen="Arriaga",
        cedis_destino="Silao",
        toneladas=5,
    )
    assert r.codigo == "sin_alcance"


def test_transferencia_mismo_cedis_y_exceso(llamar):
    r = llamar(
        "jefe_almacen",
        "transferir_inventario",
        producto="VAR-038",
        cedis_origen="Silao",
        cedis_destino="Silao",
        toneladas=100000,
    )
    assert r.ok and not r.datos["ejecutable"]
    assert not _regla(r, "cedis_distintos")["ok"]
    assert not _regla(r, "existencia_en_origen")["ok"]


def test_pago_que_excede_saldo(llamar, conn_admin):
    folio, saldo = conn_admin.execute(
        "SELECT f.folio, ca.saldo FROM erp.facturas f JOIN erp.cartera ca ON ca.factura_id = f.id "
        "WHERE ca.saldo > 1000 ORDER BY f.id LIMIT 1"
    ).fetchone()
    r = llamar(
        "analista_finanzas",
        "registrar_pago",
        factura=folio,
        monto=float(saldo) + 500,
        referencia="TRF-PRUEBA-01",
    )
    assert r.ok and not r.datos["ejecutable"]
    assert not _regla(r, "monto_no_excede_saldo")["ok"]
    ok = llamar(
        "analista_finanzas",
        "registrar_pago",
        factura=folio,
        monto=float(saldo) / 2,
        referencia="TRF-PRUEBA-02",
    )
    assert ok.ok and ok.datos["ejecutable"], ok.datos["validaciones"]


def test_pago_con_monto_negativo_es_entrada_invalida(llamar):
    r = llamar("analista_finanzas", "registrar_pago", factura="FA-1", monto=-5, referencia="abc")
    assert r.codigo == "entrada_invalida"


def test_propuesta_queda_auditada(llamar, conn_admin):
    r = llamar(
        "jefe_almacen",
        "transferir_inventario",
        producto="VAR-038",
        cedis_origen="Silao",
        cedis_destino="Arriaga",
        toneladas=1,
    )
    fila = conn_admin.execute(
        "SELECT usuario_id, herramienta, detalle->>'transaccion_id' FROM erp.auditoria "
        "WHERE tipo_evento = 'transaccion_propuesta' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert fila == (6, "transferir_inventario", r.datos["id"])
