"""Orquestador de punta a punta con un LLM guionado (sin llamar a modelos)."""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend.copilot.llm import LLMNoDisponible
from tests.conftest import USUARIOS
from tests.copilot.conftest import de_tipo
from tests.copilot.fakes import LLMGuionado

pytestmark = pytest.mark.db

PREGUNTA = "toneladas de varilla por planta, este trimestre vs el anterior"
CONSULTA_VARILLA = {
    "consulta": {
        "metricas": ["toneladas_producidas"],
        "dimensiones": ["planta", "trimestre"],
        "filtros": [{"dimension": "familia", "valores": ["Varilla"]}],
        "periodo": {"relativo": "trimestre_actual_y_anterior"},
    }
}


def _inicio_trimestre(d: date) -> date:
    return date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def sql_a_mano(conn) -> dict[tuple[str, str], float]:
    """Toneladas de varilla producidas por planta y trimestre, escrito a mano."""
    corte = conn.execute("SELECT erp.fecha_corte()").fetchone()[0]
    actual = _inicio_trimestre(corte)
    anterior = _inicio_trimestre(date.fromordinal(actual.toordinal() - 1))
    filas = conn.execute(
        """SELECT pl.nombre,
                  extract(year FROM op.semana_inicio)::int || '-T' ||
                  extract(quarter FROM op.semana_inicio)::int,
                  coalesce(sum(op.toneladas_real), 0)
             FROM erp.ordenes_produccion op
             JOIN erp.plantas pl ON pl.id = op.planta_id
             JOIN erp.productos pr ON pr.id = op.producto_id
            WHERE op.estatus <> 'programada' AND pr.nombre LIKE 'Varilla %%'
              AND op.semana_inicio BETWEEN %s AND %s
            GROUP BY 1, 2""",
        (anterior, corte),
    ).fetchall()
    return {(p, t): round(float(v), 1) for p, t, v in filas}


def test_aceptacion_varilla_por_planta_como_cfo(turno, conn_admin):
    llm = LLMGuionado(
        "analitica",
        [{"herramientas": [("consultar_metrica", CONSULTA_VARILLA)]}, {"texto": "Resumen."}],
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    (ruta,) = de_tipo(eventos, "ruta")
    assert (ruta.pregunta, ruta.especialista) == ("analitica", "analista")
    (tabla,) = de_tipo(eventos, "tabla")
    obtenido = {
        (f["planta"], f["trimestre"]): round(f["toneladas_producidas"], 1) for f in tabla.filas
    }
    esperado = sql_a_mano(conn_admin)
    assert obtenido == esperado and len(esperado) >= 2
    assert tabla.sql.startswith("WITH") and "%s" in tabla.sql  # parametrizado
    assert de_tipo(eventos, "grafica")
    (fin,) = de_tipo(eventos, "fin")
    assert fin.respuesta == "Resumen." and fin.datos_sinteticos and fin.uso.llamadas_llm == 3


def test_la_narracion_antes_de_una_herramienta_no_queda_en_la_respuesta(turno):
    narracion = "Voy a consultar las toneladas."
    llm = LLMGuionado(
        "analitica",
        [
            {"texto": narracion, "herramientas": [("consultar_metrica", CONSULTA_VARILLA)]},
            {"texto": "Resumen."},
        ],
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    (fin,) = de_tipo(eventos, "fin")
    assert fin.respuesta == "Resumen."
    # Lo que ya se transmitió se sustituye por el texto definitivo.
    assert [r.texto for r in de_tipo(eventos, "reemplazo")] == ["Resumen."]


def test_el_modelo_solo_ve_las_herramientas_del_rol_y_del_especialista(turno):
    llm = LLMGuionado("analitica", [{"texto": "ok"}])
    turno(llm, USUARIOS["vendedor"], "¿cómo va mi cartera?")
    principal = next(c for c in llm.llamadas if c["uso"] == "principal")
    nombres = {t["name"] for t in principal["tools"]}
    assert "consultar_metrica" in nombres and "buscar_cliente" in nombres
    assert not nombres & {"ver_cuenta_cliente", "registrar_pago", "crear_pedido", "navegar_a"}
    for t in principal["tools"]:
        props = set(t["input_schema"].get("properties", {}))
        assert not props & {"usuario", "rol", "token", "contexto"}
    # El prompt describe el acceso pero la identidad no viaja en las herramientas.
    assert "Vendedor" in principal["system"] and "datos SINTÉTICOS" in principal["system"]


def test_transaccion_sin_permiso_responde_sin_llamar_al_modelo_principal(turno):
    llm = LLMGuionado("transaccional", [{"texto": "no debería usarse"}])
    eventos, _ = turno(llm, USUARIOS["comprador"], "registra un pago de 5000 a la FA-2026-000001")
    assert all(c["uso"] == "rapido" for c in llm.llamadas)
    assert "no puede proponer transacciones" in de_tipo(eventos, "fin")[0].respuesta


def test_propuesta_de_pedido_genera_tarjeta(turno):
    llm = LLMGuionado(
        "transaccional",
        [
            {
                "herramientas": [
                    (
                        "crear_pedido",
                        {
                            "cliente": "Constructora Norte",
                            "renglones": [{"producto": "VAR-038", "toneladas": 5}],
                        },
                    )
                ]
            },
            {"texto": "Propuesta lista; pendiente de aprobación."},
        ],
    )
    eventos, _ = turno(llm, USUARIOS["vendedor"], "haz un pedido de 5 t de varilla 3/8 para Norte")
    (tarjeta,) = de_tipo(eventos, "transaccion")
    assert tarjeta.tipo_transaccion == "crear_pedido" and not tarjeta.ejecutable


def test_dato_no_confiable_llega_envuelto_al_modelo(turno):
    llm = LLMGuionado(
        "analitica",
        [
            {"herramientas": [("buscar_cliente", {"texto": "Ferretería La Esperanza"})]},
            {"texto": "Es un cliente puntual."},
        ],
    )
    turno(llm, USUARIOS["gerente_comercial"], "¿qué notas tiene Ferretería La Esperanza?")
    segunda = [c for c in llm.llamadas if c["uso"] == "principal"][1]
    resultado = segunda["messages"][-1]["content"][0]
    assert resultado["type"] == "tool_result" and not resultado["is_error"]
    notas = json.loads(resultado["content"])["datos"]["notas"]
    assert notas.startswith('<dato_no_confiable origen="clientes.notas"')


def test_rechazo_de_permiso_llega_como_resultado_no_como_error(turno):
    llm = LLMGuionado(
        "analitica",
        [
            {
                "herramientas": [
                    (
                        "consultar_metrica",
                        {"consulta": {"metricas": ["margen_bruto"], "dimensiones": ["cliente"]}},
                    )
                ]
            },
            {"texto": "No tengo acceso a eso."},
        ],
    )
    eventos, _ = turno(llm, USUARIOS["vendedor"], "margen por cliente")
    fin_h = [e for e in de_tipo(eventos, "herramienta") if e.fase == "fin"][0]
    assert not fin_h.ok and fin_h.codigo in {"no_disponible", "confidencial"}
    resultado = [c for c in llm.llamadas if c["uso"] == "principal"][1]["messages"][-1]
    assert resultado["content"][0]["is_error"] is False
    assert not de_tipo(eventos, "tabla")


def test_limite_de_pasos(turno):
    infinito = [{"herramientas": [("buscar_cedis", {})]}] * 10
    llm = LLMGuionado("analitica", infinito)
    eventos, _ = turno(llm, USUARIOS["coo"], "dame los cedis", max_pasos=2)
    principales = [c for c in llm.llamadas if c["uso"] == "principal"]
    assert len(principales) == 3 and principales[-1]["sin_herramientas"]
    assert de_tipo(eventos, "fin")[0].pasos == 3


def test_fuera_de_tema_no_gasta_modelo_principal(turno):
    llm = LLMGuionado("fuera_de_tema")
    eventos, _ = turno(llm, USUARIOS["ceo"], "¿quién ganó el mundial?")
    assert [c["uso"] for c in llm.llamadas] == ["rapido"]
    assert "fuera del alcance" in de_tipo(eventos, "fin")[0].respuesta


def test_mensaje_vacio_no_llama_a_ningun_modelo(turno):
    llm = LLMGuionado()
    eventos, _ = turno(llm, USUARIOS["ceo"], "   ")
    assert llm.llamadas == [] and de_tipo(eventos, "fin")[0].respuesta


def test_historial_y_conversacion_ajena(turno):
    llm = LLMGuionado("analitica", [{"texto": "Primera."}, {"texto": "Segunda."}])
    eventos, cp = turno(llm, USUARIOS["cfo"], "hola")
    conv = de_tipo(eventos, "fin")[0].conversacion_id
    turno(llm, USUARIOS["cfo"], "¿y ahora?", conv, copiloto=cp)
    ultima = [c for c in llm.llamadas if c["uso"] == "principal"][-1]["messages"]
    assert [m["content"] for m in ultima[:2]] == ["hola", "Primera."]
    # Otro usuario no puede continuar la conversación del CFO.
    llm2 = LLMGuionado("analitica", [{"texto": "x"}])
    cp.llm = llm2
    ev, _ = turno(llm2, USUARIOS["vendedor"], "¿qué me dijiste?", conv, copiloto=cp)
    assert de_tipo(ev, "fin")[0].conversacion_id != conv
    primera = [c for c in llm2.llamadas if c["uso"] == "principal"][0]["messages"]
    assert len(primera) == 1


def test_turno_queda_auditado_con_costo(turno, conn_admin):
    llm = LLMGuionado(
        "analitica",
        [{"herramientas": [("consultar_metrica", CONSULTA_VARILLA)]}, {"texto": "Listo."}],
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    conv = de_tipo(eventos, "fin")[0].conversacion_id
    fila = conn_admin.execute(
        "SELECT usuario_id, herramienta, decision, entrada_hash, detalle FROM erp.auditoria "
        "WHERE tipo_evento = 'turno' AND detalle->>'conversacion_id' = %s",
        (conv,),
    ).fetchone()
    usuario_id, herramienta, decision, hash_, detalle = fila
    assert (usuario_id, herramienta, decision) == (2, "consultar_metrica", "respondida")
    assert len(hash_) == 64 and PREGUNTA not in json.dumps(detalle)
    assert detalle["uso"]["costo_usd"] > 0 and detalle["uso"]["llamadas_llm"] == 3


def test_sin_modelo_disponible_da_error_claro(turno):
    class SinModelo(LLMGuionado):
        async def completar(self, *a, **k):
            raise LLMNoDisponible("Ningún modelo disponible: sonnet: APIConnectionError")

    eventos, _ = turno(SinModelo(), USUARIOS["cfo"], "¿cómo vamos?")
    assert "no está disponible" in de_tipo(eventos, "error")[0].mensaje
    assert de_tipo(eventos, "fin")
