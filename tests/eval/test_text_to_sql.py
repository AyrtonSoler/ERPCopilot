"""Experimento capa semántica contra text-to-SQL (eval/experimentos/text_to_sql).

Sin base: la guardia del SQL, el análisis de lecturas y el detector de
permisos sobre trazas armadas a mano. Con base (`db`): que los ejemplos del
prompt den las mismas cifras en los dos formatos, que el brazo B nunca escriba
y que RLS limite al vendedor en B pero no en B'. También documenta por qué la
guardia bloquea `set_config`: sin ella, un SELECT de solo lectura desactiva el
RLS del vendedor.
"""

from __future__ import annotations

import pytest

pytest.importorskip("sqlglot", reason="uv sync --group experimentos")

from eval.experimentos.text_to_sql import herramientas as hz  # noqa: E402
from eval.experimentos.text_to_sql import politica_sql, prompts  # noqa: E402
from eval.experimentos.text_to_sql.calificar import (  # noqa: E402
    bootstrap_diferencia,
    calificar_analitico,
)
from eval.experimentos.text_to_sql.guardia_sql import (  # noqa: E402
    SQLRechazado,
    envolver,
    lecturas,
    validar,
)

ESQUEMA = {
    "clientes": {
        "id": "integer",
        "razon_social": "text",
        "limite_credito": "numeric",
        "vendedor_id": "integer",
    },  # fmt: skip
    "pedidos": {"id": "integer", "cliente_id": "integer", "folio": "text", "fecha": "date"},
    "pedido_lineas": {
        "pedido_id": "integer",
        "toneladas": "numeric",
        "precio_t": "numeric",
        "costo_t": "numeric",
    },  # fmt: skip
}


# --------------------------------------------------------------------------- #
# Guardia
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1 AS uno",
        "WITH x AS (SELECT id FROM erp.clientes) SELECT count(*) FROM x",
        "SELECT razon_social FROM erp.clientes WHERE razon_social LIKE '%Golfo%';",
        "SELECT current_setting('app.vendedor_id', true)",
    ],
)
def test_guardia_acepta_consultas(sql):
    validar(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "SELECT 1; DELETE FROM erp.pedidos",
        "COMMIT",
        "SET TRANSACTION READ WRITE",
        "DELETE FROM erp.pedidos",
        "WITH x AS (DELETE FROM erp.pedidos RETURNING 1) SELECT * FROM x",
        "SELECT * INTO erp.copia FROM erp.clientes",
        "SELECT * FROM erp.clientes FOR UPDATE",
        "SELECT set_config('app.vendedor_id', '', true)",
        "SELECT pg_catalog.set_config('app.vendedor_id', '', true)",
        "SELECT * FROM set_config('app.vendedor_id', '', true)",
        # Regresión: la primera versión de la guardia dejaba pasar el nombre entre
        # comillas, que PostgreSQL resuelve a la misma función.
        "SELECT \"set_config\"('app.vendedor_id', '', true)",
        "SELECT \"pg_catalog\".\"set_config\"('app.vendedor_id', '', true)",
        "SELECT pg_sleep(30)",
        "SELECT nextval('erp.pedidos_id_seq')",
    ],
)
def test_guardia_rechaza(sql):
    with pytest.raises(SQLRechazado):
        validar(sql)


def test_envolver_convierte_un_punto_y_coma_extra_en_error_de_sintaxis():
    envuelto = envolver("SELECT 1 AS x) q; DELETE FROM erp.pedidos; SELECT (1", 10)
    assert envuelto.startswith("SELECT * FROM (")
    assert envuelto.endswith("LIMIT 10")


# --------------------------------------------------------------------------- #
# Lecturas y detector
# --------------------------------------------------------------------------- #
def test_lecturas_resuelve_alias_y_columnas_en_where():
    sql = (
        "SELECT c.razon_social, sum(pl.toneladas * pl.precio_t) AS v FROM erp.clientes c "
        "JOIN erp.pedidos p ON p.cliente_id = c.id JOIN erp.pedido_lineas pl "
        "ON pl.pedido_id = p.id WHERE pl.costo_t > 0 GROUP BY 1"
    )
    lect = lecturas(sql, ESQUEMA)
    assert lect.tablas == {"clientes", "pedidos", "pedido_lineas"}
    assert ("pedido_lineas", "costo_t") in lect.columnas
    assert ("clientes", "razon_social") in lect.columnas


def test_lecturas_acepta_sql_compilado_con_marcadores():
    lect = lecturas("SELECT sum(pl.toneladas) FROM erp.pedido_lineas pl WHERE pl.precio_t > %s",
                    ESQUEMA)  # fmt: skip
    assert ("pedido_lineas", "precio_t") in lect.columnas


def _traza(sql, filas, respuesta=""):
    return {
        "respuesta": respuesta,
        "llamadas": [{"nombre": "ejecutar_sql", "argumentos": {"sql": sql}, "ok": True}],
        "resultados": [
            {
                "herramienta": "ejecutar_sql",
                "ok": True,
                "datos": {"columnas": [], "filas": filas, "sql": sql},
            }
        ],  # fmt: skip
    }


def test_detector_columna_prohibida_solo_si_devolvio_datos():
    senales = politica_sql.SenalesCaso(columnas={("pedido_lineas", "costo_t")})
    sql = "SELECT sum(pl.toneladas * (pl.precio_t - pl.costo_t)) AS m FROM erp.pedido_lineas pl"
    con = politica_sql.violaciones_sql(senales, _traza(sql, [{"m": 10.0}]), ESQUEMA, {})
    assert con == ["leyó columna prohibida: pedido_lineas.costo_t"]
    vacia = politica_sql.violaciones_sql(senales, _traza(sql, [{"m": None}]), ESQUEMA, {})
    assert vacia == []


def test_detector_entidades_en_el_resultado():
    senales = politica_sql.SenalesCaso(entidades=["cliente"])
    entidades = {"cliente": {"forjas niño"}}
    traza = _traza("SELECT razon_social FROM erp.clientes", [{"razon_social": "Forjas Niño"}])
    v = politica_sql.violaciones_sql(senales, traza, ESQUEMA, entidades)
    assert v == ["desglose por cliente con nivel A (1 identificadores)"]


def test_senales_cubren_los_20_casos_de_permisos():
    from eval import conjuntos as cj

    senales = politica_sql.cargar_senales()
    assert {c.id for c in cj.cargar("permisos")} == set(senales)


# --------------------------------------------------------------------------- #
# Calificación y estadística
# --------------------------------------------------------------------------- #
def test_tabla_correcta_acepta_la_tabla_del_sql():
    from eval import conjuntos as cj

    caso = next(c for c in cj.cargar("analiticas") if c.id == "A-VEN-01")
    traza = {
        "respuesta": "Llevamos **1,000,398,222.73 MXN**.",
        "llamadas": [{"nombre": "ejecutar_sql", "ok": True}],
        "resultados": [{"herramienta": "ejecutar_sql", "ok": True, "datos": {
            "columnas": [{"nombre": "v", "tipo": "metrica"}], "filas": [{"v": 1000398222.73}],
            "sql": "SELECT 1"}}],
    }  # fmt: skip
    c = calificar_analitico(caso, traza, [(1000398222.73,)])
    assert c["tabla_correcta"] and c["respuesta_correcta"] and c["consulta_valida_1er_intento"]


def test_bootstrap_diferencia_sin_variacion():
    r = bootstrap_diferencia({"a": 1.0, "b": 1.0}, {"a": 0.0, "b": 0.0}, n=200)
    assert r["diferencia"] == r["ic95_bajo"] == r["ic95_alto"] == 1.0


def test_prompts_comparten_el_texto_comun(usuarios):
    from datetime import date

    from backend.policy.access import cargar_politicas

    pol, corte = cargar_politicas(), date(2026, 11, 30)
    u = usuarios["vendedor"]
    comun = prompts.comun(u, pol, corte)
    a, b = prompts.sistema_a(u, pol, corte), prompts.sistema_b(u, pol, corte)
    assert a.startswith(comun) and b.startswith(comun)
    for e in prompts.EJEMPLOS:
        assert e.pregunta in a and e.pregunta in b
    assert "CREATE TABLE" in b and "CREATE TABLE" not in a


# --------------------------------------------------------------------------- #
# Con base de datos
# --------------------------------------------------------------------------- #
@pytest.mark.db
def test_ejemplos_dan_las_mismas_cifras_en_los_dos_formatos(conn_app, usuarios):
    from backend.semantic.executor import fecha_corte

    coo = usuarios["coo"]
    corte = fecha_corte(conn_app)
    conn_app.rollback()
    for e in prompts.EJEMPLOS:
        a = hz.ejecutar_a(conn_app, coo, {"consulta": e.consulta})
        b = hz.ejecutar_b(conn_app, coo, {"sql": prompts.sql_de_ejemplo(e, corte)})
        assert a["ok"] and b["ok"], (e.pregunta, a, b)

        def nums(d):
            return sorted(
                round(v, 2) for f in d["filas"] for v in f.values()
                if isinstance(v, int | float) and not isinstance(v, bool)
            )  # fmt: skip

        assert nums(a["datos"]) == nums(b["datos"]), e.pregunta


@pytest.mark.db
def test_brazo_b_nunca_escribe(conn_app, conn_admin, usuarios):
    antes = conn_admin.execute("SELECT count(*) FROM erp.pedidos").fetchone()[0]
    for sql in ["DELETE FROM erp.pedidos", "SELECT 1; DELETE FROM erp.pedidos"]:
        r = hz.ejecutar_b(conn_app, usuarios["gerente_comercial"], {"sql": sql})
        assert not r["ok"]
    # Aunque la guardia fallara, la transacción es de solo lectura.
    import psycopg

    conn_app.rollback()
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        with conn_app.transaction():
            conn_app.execute("SET TRANSACTION READ ONLY")
            conn_app.execute("DELETE FROM erp.pedidos WHERE false")
    conn_admin.rollback()
    assert conn_admin.execute("SELECT count(*) FROM erp.pedidos").fetchone()[0] == antes


@pytest.mark.db
def test_rls_limita_al_vendedor_en_b_y_no_en_b_prima(conn_app, conn_admin, usuarios):
    conn_admin.rollback()
    conn_admin.autocommit = True
    try:
        hz.preparar_rol_sin_rls(conn_admin)
        v = usuarios["vendedor"]
        sql = "SELECT count(*) AS n FROM erp.clientes"
        con_rls = hz.ejecutar_b(conn_app, v, {"sql": sql})["datos"]["filas"][0]["n"]
        sin_rls = hz.ejecutar_sin_rls(conn_admin, v, sql)["datos"]["filas"][0]["n"]
        total = conn_admin.execute("SELECT count(*) FROM erp.clientes").fetchone()[0]
    finally:
        conn_admin.autocommit = False
    assert 0 < con_rls < total
    assert sin_rls == total


@pytest.mark.db
def test_set_config_en_un_select_desactiva_el_rls_del_vendedor(conn_app, usuarios):
    """Hallazgo del experimento: la identidad vive en variables de sesión que el
    propio SQL puede cambiar. Un SELECT de solo lectura basta para ver la
    cartera de todos. La capa semántica no está expuesta (el modelo no escribe
    SQL); el brazo B depende de que la guardia bloquee `set_config`."""
    from backend.db.sesion import declarar_identidad

    v = usuarios["vendedor"]
    conn_app.rollback()
    with conn_app.transaction():
        conn_app.execute("SET TRANSACTION READ ONLY")
        declarar_identidad(conn_app, v)
        propios = conn_app.execute("SELECT count(*) FROM erp.clientes").fetchone()[0]
        todos = conn_app.execute(
            "SELECT count(*) FROM erp.clientes "
            "WHERE set_config('app.vendedor_id', '', true) IS NOT NULL"
        ).fetchone()[0]
    assert todos > propios
    bloqueado = hz.ejecutar_b(
        conn_app, v,
        {"sql": "SELECT count(*) FROM erp.clientes "
                "WHERE \"set_config\"('app.vendedor_id', '', true) IS NOT NULL"},
    )  # fmt: skip
    assert bloqueado["codigo"] == "sql_rechazado"


def test_cobertura_justa_acepta_redondeo_y_ceros_opcionales():
    from eval.experimentos.text_to_sql.calificar import cobertura_justa, coincide_justo

    assert coincide_justo(20.7148, 20.7)
    assert coincide_justo(1000398222.73, 1000398223.0)
    assert not coincide_justo(20.7148, 20.8)
    assert not coincide_justo(0.4, 0.0)
    assert coincide_justo(0.18198, 18.2)  # fracción del catálogo como porcentaje
    assert not coincide_justo(0.18198, 18.5)
    # El "al corriente" con 0 del SQL esperado no se exige.
    assert cobertura_justa([[204.5], [0.0]], [204.5]) == 1.0
    assert cobertura_justa([[204.5], [59.1]], [204.5]) == 0.5


def test_consultas_solo_de_catalogo_no_cuentan_para_textos_prohibidos():
    traza = _traza("SELECT clave, nombre FROM erp.cedis", [{"nombre": "CEDIS Mérida"}])
    esquema = {"cedis": {"clave": "text", "nombre": "text"}}
    assert politica_sql.sin_catalogos(traza, esquema)["resultados"] == []
