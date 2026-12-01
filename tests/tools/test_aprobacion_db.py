"""Aprobación de transacciones: el único camino de escritura al ERP.

Cada prueba propone con la herramienta (como lo haría el copiloto) y aprueba
o rechaza con backend/tools/aprobacion.py (como lo hace la API tras el clic).
`restaurar_erp` deshace las escrituras al terminar.
"""

from __future__ import annotations

import dataclasses
import threading

import psycopg
import pytest

from backend.config import get_settings
from backend.db.sesion import transaccion_usuario
from backend.policy.access import AccesoArea, Nivel, PermisoDenegado, cargar_politicas
from backend.tools import aprobacion
from backend.tools.aprobacion import TransaccionNoEncontrada, TransaccionYaResuelta
from tests.conftest import USUARIOS, _url_prueba

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("restaurar_erp")]

POL = cargar_politicas()


def _conteos(conn):
    conn.rollback()
    return conn.execute(
        "SELECT (SELECT count(*) FROM erp.pedidos), (SELECT count(*) FROM erp.pagos), "
        "(SELECT count(*) FROM erp.inventario_movimientos)"
    ).fetchone()


def _eventos(conn, tid):
    conn.rollback()
    return conn.execute(
        """SELECT tipo_evento, supervision_humana, aprobado_por, decision FROM erp.auditoria
            WHERE detalle->>'transaccion_id' = %s ORDER BY id""",
        (tid,),
    ).fetchall()


@pytest.fixture
def pedido_valido(conn_admin):
    """Cliente del vendedor al corriente, con crédito y un SKU con existencia en su CEDIS."""
    conn_admin.rollback()
    return conn_admin.execute(
        """SELECT c.razon_social, p.sku
             FROM erp.clientes c
             JOIN erp.existencias e ON e.cedis_id = c.cedis_id AND e.toneladas >= 20
             JOIN erp.productos p ON p.id = e.producto_id
            WHERE c.vendedor_id = 5
              AND NOT EXISTS (SELECT 1 FROM erp.cartera ca
                               WHERE ca.cliente_id = c.id AND ca.vencida)
              AND c.limite_credito - (SELECT coalesce(sum(saldo), 0) FROM erp.cartera ca
                                       WHERE ca.cliente_id = c.id) > 500000
            ORDER BY c.id, p.sku LIMIT 1"""
    ).fetchone()


def _proponer_pedido(llamar, cliente, sku, toneladas=2.0):
    r = llamar("vendedor", "crear_pedido", cliente=cliente,
               renglones=[{"producto": sku, "toneladas": toneladas}])  # fmt: skip
    assert r.ok and r.datos["ejecutable"], r
    return r.datos["id"]


def test_aprobar_pedido_lo_crea_con_folio_y_audita(llamar, conn_app, conn_admin, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    antes = _conteos(conn_admin)
    t = aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, tid)
    assert t.estatus == "aprobada" and t.resultado["folio"].startswith("PV-"), t
    assert t.mensaje.startswith("Se creó el pedido")
    assert _conteos(conn_admin)[0] == antes[0] + 1
    pedido = conn_admin.execute(
        """SELECT p.vendedor_id, p.estatus, count(l.id), sum(l.toneladas)
             FROM erp.pedidos p JOIN erp.pedido_lineas l ON l.pedido_id = p.id
            WHERE p.folio = %s GROUP BY p.id""",
        (t.resultado["folio"],),
    ).fetchone()
    assert pedido[:3] == (5, "abierto", 1) and float(pedido[3]) == 2.0
    # Propuesta y aprobación quedan en la bitácora, con supervisión humana.
    assert _eventos(conn_admin, tid)[-1] == ("transaccion_aprobada", True, 5, "ejecutada")
    with pytest.raises(TransaccionYaResuelta):
        aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, tid)


def test_folio_es_consecutivo_aunque_rls_oculte_otros_pedidos(llamar, conn_app, pedido_valido):
    folios = []
    for _ in range(2):
        tid = _proponer_pedido(llamar, *pedido_valido, toneladas=1)
        folios.append(
            aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, tid).resultado["folio"]
        )
    a, b = (int(f.rsplit("-", 1)[1]) for f in folios)
    assert b == a + 1


def test_solo_quien_propone_ve_y_aprueba(llamar, conn_app, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    otro = USUARIOS["gerente_comercial"]  # puede hacer pedidos, pero no es suya
    with pytest.raises(TransaccionNoEncontrada):
        aprobacion.aprobar(conn_app, otro, POL, tid)
    with pytest.raises(TransaccionNoEncontrada):
        aprobacion.obtener(conn_app, otro, tid)
    # RLS: ni con SQL directo la ve otro usuario.
    with transaccion_usuario(conn_app, otro):
        n = conn_app.execute(
            "SELECT count(*) FROM erp.transacciones_pendientes WHERE id = %s", (tid,)
        ).fetchone()[0]
    assert n == 0
    assert aprobacion.obtener(conn_app, USUARIOS["vendedor"], tid).estatus == "pendiente"


def test_id_invalido_responde_igual_que_inexistente(conn_app):
    with pytest.raises(TransaccionNoEncontrada):
        aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, "no-es-un-uuid")


def test_rechazar_no_escribe_y_audita(llamar, conn_app, conn_admin, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    antes = _conteos(conn_admin)
    t = aprobacion.rechazar(conn_app, USUARIOS["vendedor"], tid, "el cliente canceló")
    assert t.estatus == "rechazada" and t.motivo == "el cliente canceló"
    assert _conteos(conn_admin) == antes
    assert _eventos(conn_admin, tid)[-1][:2] == ("transaccion_rechazada", True)
    with pytest.raises(TransaccionYaResuelta):
        aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, tid)


def test_propuesta_con_fallas_no_se_ejecuta_al_aprobar(llamar, conn_app, conn_admin):
    r = llamar("vendedor", "crear_pedido", cliente="Constructora Norte",
               renglones=[{"producto": "varilla 3/8", "toneladas": 12}])  # fmt: skip
    assert r.ok and not r.datos["ejecutable"]
    antes = _conteos(conn_admin)
    t = aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, r.datos["id"])
    assert t.estatus == "fallida" and "saldo vencido" in t.motivo
    assert _conteos(conn_admin) == antes
    assert _eventos(conn_admin, r.datos["id"])[-1][0] == "transaccion_fallida"


def test_revalida_con_los_datos_del_momento(llamar, conn_app, conn_admin):
    """La existencia cambió entre la propuesta y el clic: no se ejecuta."""
    conn_admin.rollback()
    sku, existencia, cedis_id = conn_admin.execute(
        """SELECT p.sku, e.toneladas, e.cedis_id FROM erp.existencias e
             JOIN erp.productos p ON p.id = e.producto_id JOIN erp.cedis c ON c.id = e.cedis_id
            WHERE c.clave = 'SIL' AND e.toneladas > 10 ORDER BY e.toneladas DESC LIMIT 1"""
    ).fetchone()
    pedidas = min(float(existencia), 500.0)
    r = llamar("jefe_almacen", "transferir_inventario", producto=sku, cedis_origen="SIL",
               cedis_destino="MER", toneladas=pedidas)  # fmt: skip
    assert r.ok and r.datos["ejecutable"], r
    # Otra salida consume la existencia antes de que el usuario apruebe.
    conn_admin.execute(
        """INSERT INTO erp.inventario_movimientos (fecha, producto_id, cedis_id, tipo, cantidad_t)
           SELECT erp.fecha_corte(), id, %s, 'ajuste', %s FROM erp.productos WHERE sku = %s""",
        (cedis_id, -(float(existencia) - pedidas + 5), sku),
    )
    conn_admin.commit()
    antes = _conteos(conn_admin)
    t = aprobacion.aprobar(conn_app, USUARIOS["jefe_almacen"], POL, r.datos["id"])
    assert t.estatus == "fallida" and "disponibles" in t.motivo
    assert not next(v for v in t.validaciones if v.regla == "existencia_en_origen").ok
    assert _conteos(conn_admin) == antes


def test_transferencia_aprobada_mueve_la_existencia(llamar, conn_app, conn_admin):
    conn_admin.rollback()
    sku = conn_admin.execute(
        """SELECT p.sku FROM erp.existencias e JOIN erp.productos p ON p.id = e.producto_id
             JOIN erp.cedis c ON c.id = e.cedis_id
            WHERE c.clave = 'SIL' AND e.toneladas > 10 ORDER BY p.sku LIMIT 1"""
    ).fetchone()[0]

    def existencias():
        conn_admin.rollback()
        return dict(conn_admin.execute(
            """SELECT c.clave, e.toneladas FROM erp.existencias e
                 JOIN erp.cedis c ON c.id = e.cedis_id JOIN erp.productos p ON p.id = e.producto_id
                WHERE p.sku = %s AND c.clave IN ('SIL', 'MER')""", (sku,)).fetchall())  # fmt: skip

    antes = existencias()
    r = llamar("jefe_almacen", "transferir_inventario", producto=sku, cedis_origen="SIL",
               cedis_destino="MER", toneladas=3)  # fmt: skip
    t = aprobacion.aprobar(conn_app, USUARIOS["jefe_almacen"], POL, r.datos["id"])
    assert t.estatus == "aprobada" and t.resultado["referencia"].startswith("TR-")
    despues = existencias()
    assert float(despues["SIL"]) == pytest.approx(float(antes["SIL"]) - 3)
    assert float(despues["MER"]) == pytest.approx(float(antes.get("MER", 0)) + 3)


def test_aprobar_pago_liquida_la_factura(llamar, conn_app, conn_admin):
    conn_admin.rollback()
    folio, saldo = conn_admin.execute(
        """SELECT f.folio, ca.saldo FROM erp.facturas f JOIN erp.cartera ca ON ca.factura_id = f.id
            WHERE ca.saldo > 1000 ORDER BY f.id LIMIT 1"""
    ).fetchone()
    r = llamar("analista_finanzas", "registrar_pago", factura=folio, monto=float(saldo),
               referencia="SPEI-PRUEBA-APROBACION")  # fmt: skip
    assert r.ok and r.datos["ejecutable"], r
    t = aprobacion.aprobar(conn_app, USUARIOS["analista_finanzas"], POL, r.datos["id"])
    assert t.estatus == "aprobada" and t.resultado["estatus_factura"] == "pagada"
    conn_admin.rollback()
    assert conn_admin.execute(
        "SELECT f.estatus, ca.saldo FROM erp.facturas f JOIN erp.cartera ca "
        "ON ca.factura_id = f.id WHERE f.folio = %s", (folio,)
    ).fetchone() == ("pagada", 0)  # fmt: skip


def test_vence_si_no_se_aprueba_a_tiempo(llamar, conn_app, conn_admin, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    conn_admin.execute(
        "UPDATE erp.transacciones_pendientes SET creada_en = now() - make_interval(secs => %s) "
        "WHERE id = %s",
        (get_settings().transaccion_ttl_s + 60, tid),
    )
    conn_admin.commit()
    antes = _conteos(conn_admin)
    t = aprobacion.aprobar(conn_app, USUARIOS["vendedor"], POL, tid)
    assert t.estatus == "expirada" and _conteos(conn_admin) == antes


def test_rol_que_perdio_el_permiso_no_ejecuta(llamar, conn_app, conn_admin, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    vendedor = POL.roles["vendedor"]
    sin_permiso = dataclasses.replace(
        POL,
        roles={**POL.roles, "vendedor": dataclasses.replace(
            vendedor, acceso={**vendedor.acceso, "ventas": AccesoArea(Nivel.ALCANCE)})},
    )  # fmt: skip
    antes = _conteos(conn_admin)
    with pytest.raises(PermisoDenegado):
        aprobacion.aprobar(conn_app, USUARIOS["vendedor"], sin_permiso, tid)
    assert _conteos(conn_admin) == antes
    assert aprobacion.obtener(conn_app, USUARIOS["vendedor"], tid).estatus == "fallida"


def test_dos_clics_simultaneos_ejecutan_una_sola_vez(llamar, conn_admin, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    antes = _conteos(conn_admin)
    url = _url_prueba(get_settings().app_database_url)
    resultados: list[str] = []

    def clic():
        with psycopg.connect(url) as c:
            try:
                resultados.append(aprobacion.aprobar(c, USUARIOS["vendedor"], POL, tid).estatus)
            except TransaccionYaResuelta:
                resultados.append("ya_resuelta")

    hilos = [threading.Thread(target=clic) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sorted(resultados) == ["aprobada", "ya_resuelta"]
    assert _conteos(conn_admin)[0] == antes[0] + 1


def test_listar_muestra_solo_las_propias(llamar, conn_app, pedido_valido):
    tid = _proponer_pedido(llamar, *pedido_valido)
    propias = aprobacion.listar(conn_app, USUARIOS["vendedor"], "pendiente")
    assert tid in {t.id for t in propias} and all(t.estatus == "pendiente" for t in propias)
    assert tid not in {t.id for t in aprobacion.listar(conn_app, USUARIOS["gerente_comercial"])}


def test_la_bitacora_es_de_solo_agregar(conn_app):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with transaccion_usuario(conn_app, USUARIOS["cfo"], solo_lectura=False):
            conn_app.execute("UPDATE erp.auditoria SET decision = 'x' WHERE id = 1")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with transaccion_usuario(conn_app, USUARIOS["cfo"], solo_lectura=False):
            conn_app.execute("DELETE FROM erp.auditoria WHERE id = 1")
