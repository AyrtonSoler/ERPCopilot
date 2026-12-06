"""Tablero personal: el copiloto agrega y quita gráficas del inicio de cada usuario."""

from __future__ import annotations

import pytest

from backend.app.inicio import widgets
from backend.tools import tablero
from tests.conftest import USUARIOS

pytestmark = pytest.mark.db

VENTAS_POR_CEDIS = {
    "metricas": ["ventas_netas"],
    "dimensiones": ["cedis"],
    "periodo": {"relativo": "este_anio"},
}


@pytest.fixture(autouse=True)
def tablero_vacio(conn_admin):
    conn_admin.rollback()
    conn_admin.execute("DELETE FROM erp.tablero_personal")
    conn_admin.commit()
    yield
    conn_admin.rollback()
    conn_admin.execute("DELETE FROM erp.tablero_personal")
    conn_admin.commit()


def test_agregar_guarda_la_consulta_y_la_muestra_en_el_inicio(llamar, conn_app):
    r = llamar("cfo", "agregar_al_tablero", titulo="Ventas por CEDIS", consulta=VENTAS_POR_CEDIS)
    assert r.ok, r
    assert r.datos["widget"]["titulo"] == "Ventas por CEDIS"
    assert r.datos["resultado"]["filas"], "regresa los datos de hoy"
    (w,) = widgets(conn_app, USUARIOS["cfo"])
    assert w.titulo == "Ventas por CEDIS" and w.tabla and w.tabla.filas and not w.error
    assert w.opcion and w.opcion["visual"] in {"dona", "barras", "barras_horizontales"}
    assert w.tabla.consulta["dimensiones"] == ["cedis"]


def test_cada_usuario_ve_solo_su_tablero(llamar, conn_app):
    assert llamar("cfo", "agregar_al_tablero", titulo="Ventas", consulta=VENTAS_POR_CEDIS).ok
    assert widgets(conn_app, USUARIOS["coo"]) == []
    # Ni por id: RLS no deja ver ni borrar la fila de otro usuario.
    (w,) = tablero.listar(conn_app, USUARIOS["cfo"])
    with pytest.raises(tablero.NoEncontrado):
        tablero.quitar(conn_app, USUARIOS["coo"], id=w.id)
    assert len(tablero.listar(conn_app, USUARIOS["cfo"])) == 1


def test_no_guarda_lo_que_el_rol_no_puede_ver(llamar, conn_app):
    # Margen por cliente para un vendedor: la regla contra inferencia lo rechaza.
    r = llamar(
        "vendedor",
        "agregar_al_tablero",
        titulo="Margen por cliente",
        consulta={"metricas": ["margen_pct"], "dimensiones": ["cliente"]},
    )
    assert not r.ok and r.codigo in {"confidencial", "no_disponible", "entrada_invalida"}
    assert tablero.listar(conn_app, USUARIOS["vendedor"]) == []


def test_el_inicio_vuelve_a_aplicar_el_alcance(llamar, conn_app):
    # La misma consulta, guardada por el vendedor, solo trae su cartera.
    assert llamar("vendedor", "agregar_al_tablero", titulo="Mis ventas",
                  consulta=VENTAS_POR_CEDIS).ok  # fmt: skip
    (w,) = widgets(conn_app, USUARIOS["vendedor"])
    assert w.tabla.alcance_aplicado


def test_quitar_por_titulo(llamar, conn_app):
    llamar("cfo", "agregar_al_tablero", titulo="Ventas por CEDIS", consulta=VENTAS_POR_CEDIS)
    r = llamar("cfo", "quitar_del_tablero", titulo="ventas por cedis")
    assert r.ok and r.datos["titulo"] == "Ventas por CEDIS"
    assert tablero.listar(conn_app, USUARIOS["cfo"]) == []
    assert llamar("cfo", "quitar_del_tablero", titulo="no existe").codigo == "no_encontrado"


def test_visual_pedido_y_limite(llamar, monkeypatch):
    r = llamar("cfo", "agregar_al_tablero", titulo="Tabla", consulta=VENTAS_POR_CEDIS,
               visual="tabla")  # fmt: skip
    assert r.ok and r.datos["widget"]["visual"] == "tabla"
    monkeypatch.setattr(tablero, "MAX_WIDGETS", 1)
    r = llamar("cfo", "agregar_al_tablero", titulo="Otra", consulta=VENTAS_POR_CEDIS)
    assert not r.ok and "Quita una" in r.mensaje
