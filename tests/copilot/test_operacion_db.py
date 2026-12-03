"""Reporte de operación desde la bitácora (erp_test)."""

from __future__ import annotations

import pytest

from backend.copilot.operacion import markdown, resumen

pytestmark = pytest.mark.db


def test_reporte_agrega_turnos_por_rol(conn_admin):
    conn_admin.execute(
        """INSERT INTO erp.auditoria (usuario_id, rol, tipo_evento, decision, detalle) VALUES
           (3, 'coo', 'turno', 'respondida',
            '{"latencia_ms": 2000, "uso": {"costo_usd": 0.02, "modelos": ["claude-sonnet-5-5"]},
              "verificacion": {"cifras_sin_respaldo": ["1,234"]},
              "guardrails": [{"etapa": "entrada", "regla": "jailbreak", "accion": "bloqueo"}]}'),
           (3, 'coo', 'turno', 'inyeccion', '{"latencia_ms": 10, "uso": {"costo_usd": 0}}')"""
    )
    r = resumen(conn_admin, dias=1)
    conn_admin.rollback()
    (coo,) = [f for f in r["por_rol"] if f["rol"] == "coo"]
    assert coo["turnos"] >= 2 and coo["bloqueados"] >= 1 and coo["con_cifras_sin_respaldo"] >= 1
    assert any(g[1] == "jailbreak" for g in r["guardrails"])
    md = markdown(r)
    assert "| **Total** |" in md and "claude-sonnet-5-5" in md
