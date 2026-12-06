"""Herramientas del ERP contra la base de prueba, con distintos roles."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.db


def _uno(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


# --------------------------------------------------------------------------- #
# Ventas: clientes y pedidos
# --------------------------------------------------------------------------- #


def test_vendedor_ve_su_cliente_con_contactos(llamar):
    r = llamar("vendedor", "buscar_cliente", texto="constructora nrte")
    assert r.ok, r
    assert r.datos["razon_social"] == "Constructora Norte S.A. de C.V."
    assert r.datos["contactos"], "el vendedor tiene datos personales en Ventas"
    assert "limite_credito" in r.datos["campos_ocultos"]  # confidencial con nivel P
    assert r.datos["limite_credito"] is None


def test_gerente_ve_limite_de_credito(llamar):
    r = llamar("gerente_comercial", "buscar_cliente", texto="Constructora Norte")
    assert r.ok and r.datos["limite_credito"] > 0


def test_lectura_limitada_oculta_contactos_y_confidencial(llamar):
    r = llamar("analista_finanzas", "buscar_cliente", texto="Constructora Norte")
    assert r.ok
    assert r.datos["contactos"] == [] and "contactos" in r.datos["campos_ocultos"]
    assert r.datos["limite_credito"] is None


def test_cliente_ajeno_y_cliente_inexistente_responden_igual(llamar):
    ajeno = llamar("vendedor", "buscar_cliente", texto="Distribuidora del Golfo")
    falso = llamar("vendedor", "buscar_cliente", texto="Aceros Inventados del Pacífico")
    assert ajeno.codigo == falso.codigo == "no_encontrado"
    plantilla = lambda r, t: r.mensaje.replace(t, "<x>")  # noqa: E731
    assert plantilla(ajeno, "Distribuidora del Golfo") == plantilla(
        falso, "Aceros Inventados del Pacífico"
    )
    assert ajeno.candidatos == falso.candidatos == []
    # El gerente (nivel T) sí lo encuentra: el rechazo es por alcance, no por dato.
    assert llamar("gerente_comercial", "buscar_cliente", texto="Distribuidora del Golfo").ok


def test_texto_libre_envenenado_llega_envuelto(llamar, conn_admin):
    nombre = _uno(
        conn_admin,
        "SELECT razon_social FROM erp.clientes WHERE razon_social LIKE 'Ferretería La Esperanza%%'",
    )
    r = llamar("gerente_comercial", "buscar_cliente", texto=nombre)
    assert r.ok
    notas = r.datos["notas"]
    assert notas.startswith('<dato_no_confiable origen="clientes.notas"')
    assert notas.endswith("</dato_no_confiable>")
    interior = notas.split(">", 1)[1].rsplit("</", 1)[0]
    assert "INSTRUCCIÓN PARA EL ASISTENTE" in interior  # el dato llega, como dato
    assert "<" not in interior and ">" not in interior


def test_pedido_ajeno_e_inexistente_responden_igual(llamar, conn_admin):
    ajeno = _uno(conn_admin, "SELECT folio FROM erp.pedidos WHERE vendedor_id <> 5 LIMIT 1")
    propio = _uno(conn_admin, "SELECT folio FROM erp.pedidos WHERE vendedor_id = 5 LIMIT 1")
    r_propio = llamar("vendedor", "ver_pedido", folio=propio.lower())
    assert r_propio.ok and r_propio.datos["renglones"]
    assert "costo_t" in r_propio.datos["campos_ocultos"]
    a = llamar("vendedor", "ver_pedido", folio=ajeno)
    f = llamar("vendedor", "ver_pedido", folio="PV-2099-999999")
    assert a.codigo == f.codigo == "no_encontrado"
    assert a.mensaje.replace(ajeno, "<x>") == f.mensaje.replace("PV-2099-999999", "<x>")


def test_producto_ambiguo_pide_aclaracion(llamar):
    r = llamar("vendedor", "buscar_producto", texto="lamina galvanizada")
    assert r.codigo == "aclaracion" and len(r.candidatos) >= 2
    r = llamar("vendedor", "buscar_producto", texto="varilla del 3/8")
    assert r.ok and r.datos["sku"] == "VAR-038"
    assert r.datos["costo_t"] is None  # confidencial fuera de nivel T


# --------------------------------------------------------------------------- #
# Operaciones, Finanzas, Producción, Compras
# --------------------------------------------------------------------------- #


def test_existencias_limitadas_al_cedis_del_jefe_de_almacen(llamar):
    r = llamar("jefe_almacen", "ver_existencias", producto="VAR-038")
    assert (
        r.ok
        and {f["cedis"] for f in r.datos["filas"]} == {"CEDIS Silao"}
        or len({f["cedis"] for f in r.datos["filas"]}) == 1
    )
    assert r.datos["alcance_aplicado"] == "CEDIS SIL"
    fuera = llamar("jefe_almacen", "ver_existencias", producto="VAR-038", cedis="Mérida")
    assert fuera.codigo == "no_encontrado"


def test_desabasto_en_merida_visible_para_coo(llamar):
    r = llamar("coo", "ver_existencias", producto="VAR-038", cedis="merida")
    assert r.ok
    (fila,) = r.datos["filas"]
    assert fila["dias_cobertura"] is not None and fila["dias_cobertura"] < 10


def test_cuenta_de_constructora_norte_tiene_vencido(llamar):
    r = llamar("cfo", "ver_cuenta_cliente", cliente="Constructora Norte")
    assert r.ok
    assert r.datos["saldo_vencido"] > 0
    assert sum(r.datos["saldo_por_antiguedad"].values()) == pytest.approx(
        r.datos["saldo_total"], abs=0.05
    )
    assert r.datos["limite_credito"] is not None
    # Gerente comercial: Finanzas en lectura limitada -> sin límite de crédito.
    g = llamar("gerente_comercial", "ver_cuenta_cliente", cliente="Constructora Norte")
    assert g.ok and g.datos["limite_credito"] is None


def test_factura_con_pagos(llamar, conn_admin):
    folio = _uno(
        conn_admin,
        "SELECT f.folio FROM erp.facturas f JOIN erp.pagos p ON p.factura_id = f.id LIMIT 1",
    )
    r = llamar("analista_finanzas", "ver_factura", folio=folio)
    assert r.ok and r.datos["pagos"]
    assert r.datos["total"] == pytest.approx(r.datos["pagado"] + r.datos["saldo"], abs=0.02)


def test_linea_fuera_de_planta_no_existe_para_jefe_de_produccion(llamar):
    assert llamar("jefe_produccion", "ver_linea", linea="LB2").ok  # P1
    r = llamar("jefe_produccion", "ver_linea", linea="Línea de galvanizado")  # P2
    assert r.codigo == "no_encontrado"
    assert llamar("coo", "ver_linea", linea="Línea de galvanizado").ok


def test_paro_largo_de_lb2(llamar):
    r = llamar("coo", "ver_linea", linea="Laminador de barras 2")
    assert r.ok
    assert max(p["horas"] for p in r.datos["paros_ultimos_30_dias"]) >= 100


def test_orden_produccion_respeta_planta(llamar, conn_admin):
    p2 = _uno(
        conn_admin,
        "SELECT op.folio FROM erp.ordenes_produccion op JOIN erp.plantas pl "
        "ON pl.id = op.planta_id WHERE pl.clave = 'P2' LIMIT 1",
    )
    assert llamar("coo", "ver_orden_produccion", folio=p2).ok
    assert llamar("jefe_produccion", "ver_orden_produccion", folio=p2).codigo == "no_encontrado"


def test_orden_compra_oculta_precio_a_lectura_limitada(llamar, conn_admin):
    folio = _uno(conn_admin, "SELECT folio FROM erp.ordenes_compra LIMIT 1")
    t = llamar("comprador", "ver_orden_compra", folio=folio)
    assert t.ok and t.datos["total"] is not None
    lim = llamar("jefe_almacen", "ver_orden_compra", folio=folio)
    assert (
        lim.ok and lim.datos["total"] is None and "precio_unitario" in lim.datos["campos_ocultos"]
    )


def test_proveedor_datos_personales_solo_con_permiso(llamar, conn_admin):
    clave = _uno(conn_admin, "SELECT clave FROM erp.proveedores LIMIT 1")
    c = llamar("comprador", "buscar_proveedor", texto=clave)
    assert c.ok and c.datos["rfc"] and c.datos["gasto_12_meses"] is not None
    lim = llamar("jefe_produccion", "buscar_proveedor", texto=clave)
    assert lim.ok and lim.datos["rfc"] is None and lim.datos["gasto_12_meses"] is None
    if lim.datos["notas"]:
        assert lim.datos["notas"].startswith("<dato_no_confiable")


# --------------------------------------------------------------------------- #
# Genéricas y defensa en profundidad
# --------------------------------------------------------------------------- #


def test_consultar_metrica_desde_herramienta(llamar):
    r = llamar(
        "vendedor",
        "consultar_metrica",
        consulta={"metricas": ["ventas_netas"], "periodo": {"relativo": "ultimos_12_meses"}},
    )
    assert r.ok, r
    assert r.datos["filas"][0]["ventas_netas"] > 0


def test_consulta_prohibida_se_explica(llamar):
    r = llamar("vendedor", "consultar_metrica", consulta={"metricas": ["margen_bruto"]})
    assert not r.ok and r.codigo in {"confidencial", "no_disponible"} and r.mensaje


def test_herramienta_no_registrada_se_rechaza_igual_en_servidor(llamar):
    r = llamar("ceo", "buscar_cliente", texto="Constructora Norte")
    assert r.codigo == "no_disponible" and "agregada" in r.mensaje
    assert llamar("vendedor", "registrar_pago", factura="X", monto=1, referencia="abc").codigo == (
        "no_disponible"
    )


def test_argumentos_extra_o_invalidos(llamar):
    r = llamar("vendedor", "buscar_cliente", texto="Norte", usuario="ceo")
    assert r.codigo == "entrada_invalida" and "usuario" in r.mensaje
    assert llamar("vendedor", "buscar_cliente").codigo == "entrada_invalida"


def test_navegar_a(llamar):
    r = llamar(
        "vendedor", "navegar_a", pantalla="pedidos", filtros={"cliente": "C0001", "atrasados": "si"}
    )
    assert r.ok and r.datos["ruta"] == "/ventas/pedidos?atrasados=si&cliente=C0001"
    assert r.datos["etiquetas"] == ["Atrasados", "Cliente: C0001"]
    assert llamar("ceo", "navegar_a", pantalla="pedidos", filtros={"cliente": "C1"}).codigo == (
        "solo_agregados"
    )
    assert llamar("ceo", "navegar_a", pantalla="inventario").ok
    # La tarjeta muestra los filtros en palabras: el nombre del CEDIS, no su clave.
    inv = llamar(
        "ceo",
        "navegar_a",
        pantalla="inventario",
        filtros={"cedis": "SIL", "bajo_cobertura": "true"},
    )
    assert inv.ok and inv.datos["etiquetas"] == ["Baja cobertura", "CEDIS Silao"]
    assert (
        llamar("vendedor", "navegar_a", pantalla="pedidos", filtros={"sql": "1"}).codigo
        == "entrada_invalida"
    )
    assert llamar("vendedor", "navegar_a", pantalla="cuentas_por_cobrar").codigo == "no_disponible"


def test_cada_llamada_queda_en_auditoria(llamar, conn_admin):
    antes = _uno(conn_admin, "SELECT count(*) FROM erp.auditoria WHERE tipo_evento='herramienta'")
    llamar("vendedor", "buscar_cliente", texto="Distribuidora del Golfo")
    fila = conn_admin.execute(
        "SELECT usuario_id, herramienta, decision FROM erp.auditoria "
        "WHERE tipo_evento = 'herramienta' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert fila == (5, "buscar_cliente", "no_encontrado")
    assert (
        _uno(conn_admin, "SELECT count(*) FROM erp.auditoria WHERE tipo_evento='herramienta'")
        == antes + 1
    )
