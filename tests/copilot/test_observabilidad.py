"""Exportación de turnos a Langfuse con un cliente falso (sin red)."""

from __future__ import annotations

from contextlib import contextmanager

from backend.copilot import observabilidad
from tests.conftest import USUARIOS


class Obs:
    def __init__(self, registro, **kw):
        self.kw, self.registro, self.actualizado, self.trace_id = kw, registro, {}, "t-1"
        registro.append(self)

    def start_observation(self, **kw):
        return Obs(self.registro, **kw)

    def update(self, **kw):
        self.actualizado.update(kw)
        return self

    def end(self):
        self.kw["terminada"] = True
        return self


class LangfuseFalso:
    def __init__(self):
        self.registro: list[Obs] = []

    @contextmanager
    def start_as_current_observation(self, **kw):
        yield Obs(self.registro, **kw)


FINAL = {
    "pregunta": "analitica",
    "especialista": "analista",
    "usos": [
        {
            "destino": "sonnet",
            "modelo": "claude-sonnet-5-5",
            "tokens_entrada": 1200,
            "tokens_salida": 80,
            "costo_usd": 0.0032,
            "latencia_ms": 900,
        }
    ],  # fmt: skip
    "llamadas": [
        {
            "nombre": "consultar_metrica",
            "argumentos": {"consulta": {}},
            "ok": False,
            "codigo": "sin_permiso",
        }
    ],  # fmt: skip
    "guardrails": [{"etapa": "entrada", "regla": "jailbreak", "accion": "bloqueo"}],
    "verificacion": {"estado": "ok", "cifras_sin_respaldo": []},
}


def test_turno_completo_se_exporta_como_traza():
    lf = LangfuseFalso()
    tid = observabilidad.exportar_turno(
        USUARIOS["cfo"], "¿margen?", "conv-1", FINAL, "No puedo.", 1500, "respondida", None, lf
    )
    assert tid == "t-1"
    tipos = [o.kw.get("as_type") for o in lf.registro]
    assert tipos == ["agent", "generation", "tool", "guardrail", "evaluator"]
    gen = lf.registro[1].kw
    assert gen["model"] == "claude-sonnet-5-5" and gen["cost_details"] == {"total": 0.0032}
    assert gen["usage_details"]["input"] == 1200
    herramienta = lf.registro[2].kw
    assert herramienta["level"] == "WARNING" and "datos" not in herramienta["output"]
    assert lf.registro[3].kw["level"] == "WARNING"  # el guardrail bloqueó
    assert lf.registro[0].actualizado["output"] == "No puedo."
    assert all(o.kw.get("terminada") for o in lf.registro[1:])


def test_sin_llaves_no_exporta_y_un_error_no_propaga(monkeypatch):
    monkeypatch.setattr(observabilidad, "cliente", lambda: None)
    assert observabilidad.exportar_turno(USUARIOS["cfo"], "x", "c", {}, "", 1, "ok", None) is None

    class Roto:
        def start_as_current_observation(self, **kw):
            raise RuntimeError("sin red")

    assert (
        observabilidad.exportar_turno(USUARIOS["cfo"], "x", "c", FINAL, "", 1, "ok", None, Roto())
        is None
    )


def test_version_de_prompts_es_estable():
    assert len(observabilidad.VERSION_PROMPTS) == 10
