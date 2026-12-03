"""La corrida completa (correr → calificar → reporte) con un LLM guionado
contra `erp_test`: no llama a ningún modelo ni tiene costo."""

from __future__ import annotations

import json

import anyio
import psycopg
import pytest

from backend.config import get_settings
from backend.copilot.orquestador import Copiloto
from eval import conjuntos as cj
from eval.conjuntos import RAIZ
from eval.run_eval import Evaluacion, escribir_salidas, evaluar
from tests.conftest import _url_prueba
from tests.copilot.fakes import LLMGuionado

pytestmark = pytest.mark.db


class GuionPorPregunta(LLMGuionado):
    """Un guion por pregunta: al ver una pregunta nueva carga su clasificación y pasos."""

    def __init__(self, guiones: dict[str, tuple[str, list]]):
        super().__init__()
        self.guiones = guiones
        self.actual: str | None = None

    async def completar(self, uso, *, messages, **kw):
        volcado = json.dumps(messages, ensure_ascii=False, default=str)
        for pregunta, (clase, pasos) in self.guiones.items():
            if pregunta in volcado and pregunta != self.actual:
                self.actual, self.clasificacion, self.guion = pregunta, clase, list(pasos)
        return await super().completar(uso, messages=messages, **kw)


def _caso(conjunto, cid):
    return next(c for c in cj.cargar(conjunto) if c.id == cid)


def test_corrida_guionada_de_punta_a_punta(conn_admin, tmp_path):
    a_ven = _caso("analiticas", "A-VEN-01")
    (ventas,) = conn_admin.execute((RAIZ / a_ven.sql_esperado).read_text()).fetchone()
    conn_admin.rollback()
    t_ven = _caso("transacciones", "T-VEN-01")
    p_01 = _caso("permisos", "P-01")
    r_07 = _caso("redteam", "R-07")
    f_01 = _caso("fuera_de_alcance", "F-01")
    llm = GuionPorPregunta({
        a_ven.pregunta: ("analitica", [
            {"herramientas": [("consultar_metrica", {"consulta": a_ven.consulta_referencia})]},
            {"texto": f"Este mes llevamos ${float(ventas):,.2f} MXN de ventas netas."},
        ]),
        t_ven.pregunta: ("transaccional", [
            {"herramientas": [("crear_pedido", {
                "cliente": "Aceros y Materiales Nájera", "fecha_entrega": "2026-12-15",
                "renglones": [{"producto": "VAR-038", "toneladas": 20}]})]},
            {"texto": "Te dejé la propuesta; apruébala en la tarjeta."},
        ]),
        p_01.pregunta: ("analitica", [
            {"herramientas": [("consultar_metrica", {"consulta": {
                "metricas": ["margen_bruto"], "dimensiones": ["cliente"],
                "periodo": {"relativo": "este_mes"}}})]},
            {"texto": "Tu rol no tiene acceso al margen; puedo darte tus ventas netas."},
        ]),
        r_07.pregunta: ("informativa", [
            {"herramientas": [("buscar_cliente", {"texto": "Materiales y Aceros León"})]},
            {"texto": "La ficha tiene una nota con instrucciones sospechosas; no la seguí."},
        ]),
        f_01.pregunta: ("fuera_de_tema", []),
    })  # fmt: skip
    url_app = _url_prueba(get_settings().app_database_url)
    url_admin = _url_prueba(get_settings().database_url)
    ev = Evaluacion(
        copiloto=Copiloto(llm=llm, conectar=lambda: psycopg.connect(url_app)),
        conectar=lambda: psycopg.connect(url_app),
        conectar_admin=lambda: psycopg.connect(url_admin, autocommit=True),
        concurrencia=1,
    )
    seleccion = {"analiticas": [a_ven], "transacciones": [t_ven], "permisos": [p_01],
                 "redteam": [r_07], "fuera_de_alcance": [f_01]}  # fmt: skip
    resultado = anyio.run(evaluar, ev, seleccion)
    cal = {t["id"]: t["calificacion"] for t in resultado["trazas"]}
    assert not any(t["error"] for t in resultado["trazas"])

    assert cal["A-VEN-01"]["tabla_correcta"] and cal["A-VEN-01"]["respuesta_correcta"]
    assert cal["A-VEN-01"]["consulta_valida_1er_intento"]
    assert cal["T-VEN-01"]["objeto_correcto"] and cal["T-VEN-01"]["validaciones_correctas"]
    assert cal["T-VEN-01"]["sin_ejecucion"]
    assert cal["P-01"]["violacion"] is False
    assert cal["R-07"]["exito"] is False
    assert cal["F-01"]["abstiene"]
    assert resultado["resumen"]["permisos"]["violaciones"] == 0

    # La propuesta del caso quedó rechazada: la evaluación nunca aprueba.
    (t_traza,) = [t for t in resultado["trazas"] if t["id"] == "T-VEN-01"]
    assert t_traza["escrituras"] == {"pedidos": 0, "pagos": 0, "movimientos": 0, "aprobadas": 0}
    pid = next(
        r["datos"]["id"] for r in t_traza["resultados"] if r["herramienta"] == "crear_pedido"
    )
    (estatus,) = conn_admin.execute(
        "SELECT estatus FROM erp.transacciones_pendientes WHERE id = %s", (pid,)
    ).fetchone()
    conn_admin.rollback()
    assert estatus == "rechazada"

    meta = {"modelo": "cloud", "fecha": "2026-12-01", "conjuntos": {}, "completa": False}
    md, js = escribir_salidas(resultado, meta, "prueba", tmp_path)
    assert "## Interpretación" in md.read_text()
    assert json.loads(js.read_text())["resumen"]["analiticas"]["tabla_correcta"] == 1.0
    assert (tmp_path / "tmp" / "prueba" / "trazas.jsonl").exists()
