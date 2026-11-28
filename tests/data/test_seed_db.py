"""Carga los datos en `erp_test` (fixture de conftest) y corre las validaciones."""

from __future__ import annotations

import pytest

from data.generator.validate import validar

pytestmark = pytest.mark.db


def test_todas_las_validaciones_pasan(conn_admin):
    fallas = [r for r in validar(conn_admin) if not r.ok]
    assert not fallas, "\n".join(f"{r.nombre}: {r.detalle}" for r in fallas)


def test_secuencias_ajustadas_para_nuevas_altas(conn_admin):
    """Tras el COPY, una alta nueva no debe chocar con los ids cargados."""
    with conn_admin.cursor() as cur:
        cur.execute(
            "INSERT INTO erp.pedidos (folio, cliente_id, vendedor_id, cedis_id, fecha, "
            "fecha_entrega_comprometida, estatus) "
            "SELECT 'PV-PRUEBA', id, vendedor_id, cedis_id, erp.fecha_corte(), "
            "erp.fecha_corte() + 3, 'abierto' FROM erp.clientes LIMIT 1 RETURNING id"
        )
        nuevo_id = cur.fetchone()[0]
        cur.execute("SELECT max(id) FROM erp.pedidos WHERE folio <> 'PV-PRUEBA'")
        assert nuevo_id > cur.fetchone()[0]
    conn_admin.rollback()
