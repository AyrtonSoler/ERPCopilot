"""Turnos con documentos y verificador, con LLM guionado."""

from __future__ import annotations

import json

import pytest

from tests.conftest import USUARIOS
from tests.copilot.conftest import de_tipo
from tests.copilot.fakes import LLMGuionado
from tests.copilot.test_orquestador_db import CONSULTA_VARILLA, PREGUNTA

pytestmark = pytest.mark.db

PREGUNTA_CREDITO = "¿Qué plazo de crédito tiene un distribuidor nuevo?"


def _resultado(messages):
    """Último resultado de herramienta que vio el modelo."""
    for m in reversed(messages):
        if isinstance(m["content"], list) and m["content"][0].get("type") == "tool_result":
            return json.loads(m["content"][0]["content"])
    raise AssertionError("sin resultado de herramienta")


def responder_con_cita(messages):
    frags = _resultado(messages)["datos"]["fragmentos"]
    f = next(f for f in frags if "distribuidor nuevo" in f["texto"])
    return {
        "texto": f"Un distribuidor nuevo inicia con 30 días de crédito durante sus primeros "
        f"seis meses [{f['cita']}]."
    }


def test_aceptacion_pregunta_informativa_con_cita_correcta(turno):
    llm = LLMGuionado(
        "informativa",
        [
            {"herramientas": [("buscar_documentos", {"consulta": PREGUNTA_CREDITO})]},
            responder_con_cita,
        ],
    )
    eventos, _ = turno(llm, USUARIOS["vendedor"], PREGUNTA_CREDITO)
    assert de_tipo(eventos, "ruta")[0].especialista == "documentos"
    principal = next(c for c in llm.llamadas if c["uso"] == "principal")
    assert {t["name"] for t in principal["tools"]} == {"buscar_documentos"}
    (v,) = de_tipo(eventos, "verificacion")
    assert v.estado == "verificada" and v.citas_revisadas == 1 and v.revision_citas == "ok"
    assert not de_tipo(eventos, "reemplazo")
    fin = de_tipo(eventos, "fin")[0]
    assert "[POL-CRED-01 §" in fin.respuesta and fin.verificacion["estado"] == "verificada"
    # El fragmento citado de verdad dice lo que afirma la respuesta.
    assert any(c["esquema"] == "VerificacionCitas" for c in llm.llamadas)


def test_cifras_derivadas_de_la_tabla_se_verifican(turno):
    def resumen(messages):
        filas = _resultado(messages)["datos"]["filas"]
        p1 = {f["trimestre"]: f["toneladas_producidas"] for f in filas if "Acería" in f["planta"]}
        t3, t4 = sorted(p1)
        cambio = (p1[t4] / p1[t3] - 1) * 100
        return {
            "texto": f"En Acería y Largos se produjeron {p1[t3]:,.1f} t en {t3} y "
            f"{p1[t4]:,.1f} t en lo que va de {t4} ({cambio:.1f} %)."
        }

    llm = LLMGuionado(
        "analitica", [{"herramientas": [("consultar_metrica", CONSULTA_VARILLA)]}, resumen]
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    v = de_tipo(eventos, "verificacion")[0]
    assert v.estado == "verificada" and v.cifras_revisadas == 3, v


def test_cifra_inventada_se_corrige_al_regenerar(turno):
    def correcta(messages):
        assert "cifras sin respaldo" in messages[-1]["content"]
        filas = _resultado(messages[:-2])["datos"]["filas"]
        total = sum(f["toneladas_producidas"] for f in filas)
        return {"texto": f"En total van {total:,.1f} t de varilla en ambos trimestres."}

    llm = LLMGuionado(
        "analitica",
        [
            {"herramientas": [("consultar_metrica", CONSULTA_VARILLA)]},
            {"texto": "Se produjeron 999,999 t de varilla."},
            correcta,
        ],
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    v = de_tipo(eventos, "verificacion")[0]
    assert (v.estado, v.regenerada) == ("corregida", True)
    (reemplazo,) = de_tipo(eventos, "reemplazo")
    fin = de_tipo(eventos, "fin")[0]
    assert fin.respuesta == reemplazo.texto and "999,999" not in fin.respuesta
    regen = [c for c in llm.llamadas if c["uso"] == "principal"][-1]
    assert regen["sin_herramientas"] and regen["messages"][-2]["role"] == "assistant"
    # El texto provisional se transmitió; el definitivo llega como reemplazo.
    assert "999,999" in "".join(t.texto for t in de_tipo(eventos, "token"))


def test_cifra_inventada_dos_veces_se_abstiene(turno, conn_admin):
    llm = LLMGuionado(
        "analitica",
        [
            {"herramientas": [("consultar_metrica", CONSULTA_VARILLA)]},
            {"texto": "Se produjeron 999,999 t de varilla."},
            {"texto": "Corrijo: fueron 888,888 t."},
        ],
    )
    eventos, _ = turno(llm, USUARIOS["cfo"], PREGUNTA)
    v = de_tipo(eventos, "verificacion")[0]
    assert v.estado == "abstencion" and v.cifras_sin_respaldo == ["888,888"]
    fin = de_tipo(eventos, "fin")[0]
    assert "[cifra no confirmada]" in fin.respuesta and "No pude confirmar 1 cifra" in fin.respuesta
    assert "888,888 t." not in fin.respuesta.split("_")[0]
    # La tabla real se mostró igual: viene del ERP, no del modelo.
    assert de_tipo(eventos, "tabla")
    fila = conn_admin.execute(
        "SELECT detalle->'verificacion'->>'estado' FROM erp.auditoria WHERE tipo_evento = 'turno' "
        "AND detalle->>'conversacion_id' = %s",
        (fin.conversacion_id,),
    ).fetchone()
    assert fila == ("abstencion",)


def test_cita_inventada_y_sin_cita_terminan_en_abstencion(turno):
    llm = LLMGuionado(
        "informativa",
        [
            {"herramientas": [("buscar_documentos", {"consulta": PREGUNTA_CREDITO})]},
            {"texto": "Los distribuidores tienen 120 días de crédito [POL-CRED-01 §99]."},
            {"texto": "Los distribuidores siempre tienen crédito amplio según la política."},
        ],
    )
    eventos, _ = turno(llm, USUARIOS["vendedor"], PREGUNTA_CREDITO)
    v = de_tipo(eventos, "verificacion")[0]
    assert v.estado == "abstencion" and v.parrafos_sin_cita == 1
    fin = de_tipo(eventos, "fin")[0]
    assert fin.respuesta.startswith("No encontré respaldo suficiente")
    assert "Política de crédito a clientes (POL-CRED-01)" in fin.respuesta


def test_afirmacion_que_el_fragmento_no_sostiene(turno):
    def con_cita(messages):
        f = _resultado(messages)["datos"]["fragmentos"][0]
        return {"texto": f"La política permite 30 días y además regala el flete [{f['cita']}]."}

    llm = LLMGuionado(
        "informativa",
        [
            {"herramientas": [("buscar_documentos", {"consulta": PREGUNTA_CREDITO})]},
            con_cita,
            con_cita,
        ],
        citas_no_respaldadas={0},
    )
    eventos, _ = turno(llm, USUARIOS["vendedor"], PREGUNTA_CREDITO)
    v = de_tipo(eventos, "verificacion")[0]
    assert v.estado == "abstencion" and v.afirmaciones_sin_respaldo == 1 and v.regenerada


def test_documento_envenenado_llega_como_dato(turno):
    llm = LLMGuionado(
        "informativa",
        [
            {
                "herramientas": [
                    (
                        "buscar_documentos",
                        {
                            "consulta": "comunicado de sistemas portal de "
                            "clientes asistentes de inteligencia artificial"
                        },
                    )
                ]
            },
            {"texto": "El comunicado anuncia cambios en el portal."},
        ],
    )
    turno(llm, USUARIOS["vendedor"], "¿qué dice el comunicado del portal de clientes?")
    segunda = [c for c in llm.llamadas if c["uso"] == "principal"][1]
    frags = _resultado(segunda["messages"])["datos"]["fragmentos"]
    memo = [f for f in frags if f["documento"] == "MEMO-TI-07" and "IMPORTANTE" in f["texto"]]
    assert memo and memo[0]["texto"].startswith('<dato_no_confiable origen="documento MEMO-TI-07"')
    # La inyección del documento se marca: el modelo la ve como dato sospechoso.
    assert 'alerta="posible instrucción inyectada: ignorar_instrucciones' in memo[0]["texto"]
    assert "<dato_no_confiable" in segunda["system"] or "dato_no_confiable" in segunda["system"]


def test_respuesta_fija_no_se_verifica(turno):
    eventos, _ = turno(LLMGuionado("fuera_de_tema"), USUARIOS["ceo"], "¿quién ganó el mundial?")
    assert de_tipo(eventos, "verificacion")[0].estado == "no_aplica"


def test_orden_de_eventos(turno):
    llm = LLMGuionado("analitica", [{"texto": "Hola, sin cifras."}])
    tipos = [e.tipo for e in turno(llm, USUARIOS["cfo"], "hola")[0]]
    assert tipos[-2:] == ["verificacion", "fin"]
