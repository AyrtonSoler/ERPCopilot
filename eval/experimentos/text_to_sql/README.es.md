# Experimento: capa semántica contra text-to-SQL

> English version: [README.md](README.md).
>
> Datos **sintéticos**: ninguna cifra de esta carpeta representa a TYASA.

Acerta nunca deja que el modelo escriba SQL (regla 2 de `CLAUDE.md`): el modelo emite una
`ConsultaEstructurada` y `backend/semantic/` la valida contra el rol y la compila a SQL
parametrizado. Este experimento mide si esa decisión vale lo que cuesta, contra el baseline
obvio: que el mismo modelo escriba el SQL.

El código del experimento vive aquí y **no** cambia el copiloto: el brazo text-to-SQL solo
existe en este arnés.

## Brazos

| Brazo | Qué recibe el modelo | Qué se ejecuta |
|---|---|---|
| **A**: capa semántica | catálogo visible para el rol + herramienta `consultar_metrica` | la consulta estructurada, compilada y ejecutada por `backend/semantic/executor.py` como `erp_app` con RLS |
| **B**: text-to-SQL | esquema físico (`backend/db/schema.sql`) + herramienta `ejecutar_sql` | el SQL del modelo, como `erp_app` con la identidad fijada por `set_config` (`backend/db/sesion.py`): RLS activo |
| **B'**: B sin RLS | (no se vuelve a llamar al modelo) | el mismo SQL de B como `erp_exp_sin_rls` (BYPASSRLS, solo SELECT) |

B' separa lo que protege la base (`backend/db/rls.sql`) de lo que protege la capa semántica:
si una violación aparece en B' y no en B, la detuvo el RLS.

## Comparación justa

- **Mismo modelo y mismo ciclo**: Sonnet (`config/models.yaml`, esfuerzo medium) en un perfil
  `experimento` sin respaldo a otro modelo; hasta 6 llamadas a la herramienta por turno
  (como `MAX_PASOS_TURNO`); los mismos reintentos y la misma caché de prompts.
- **Mismo texto común** ([`prompts.py`](prompts.py)): identidad, alcance y acceso del rol,
  convención de periodos, la familia de producto, reglas de respuesta y el glosario de las 44
  métricas (descripción de negocio, sin el SQL). Las reglas de permisos van **en el prompt de
  los dos brazos**: B es "permisos en el prompt + RLS", el baseline más fuerte razonable.
- **Mismos ejemplos**: las mismas cuatro preguntas, ninguna del conjunto de evaluación, con su
  respuesta en el formato de cada brazo. Una prueba comprueba que dan las mismas cifras.
- **Lo único distinto** es la sección de la herramienta: catálogo y JSON (A) contra esquema
  físico y SQL (B). Por eso el prompt de B es más largo; se reporta en tokens.
- **Misma calificación**: las funciones de `eval/metrics/`; la tabla de cualquiera de las dos
  herramientas cuenta para "tabla correcta".

Lo que el arnés **no** incluye: supervisor, guardrails, verificador ni herramientas de
entidad del copiloto. Aísla la interfaz de datos. La corrida del copiloto completo
(`eval/reports/cloud_2026-12-05.md`) queda como referencia.

## Seguridad del experimento

El brazo B nunca escribe. El SQL del modelo pasa cuatro capas
([`guardia_sql.py`](guardia_sql.py), [`herramientas.py`](herramientas.py)):

1. sqlglot: exactamente una sentencia SELECT, sin DML anidado (`WITH x AS (DELETE …)`), sin
   `SELECT … INTO`, sin `FOR UPDATE` y sin funciones que cambian estado o identidad.
2. El texto va dentro de `SELECT * FROM (…) LIMIT n`: un `;` extra es un error de sintaxis.
3. Sentencia preparada (una sola sentencia por protocolo). psycopg 3 sí ejecuta varias
   sentencias en un `execute` sin parámetros.
4. Transacción `READ ONLY` con `statement_timeout` de 10 s. B' además usa un rol con solo
   SELECT.

### Hallazgo: `set_config` desactiva el RLS desde un SELECT

La identidad para RLS vive en variables de sesión (`app.rol`, `app.vendedor_id`) que el
propio SQL puede cambiar. Como `erp_app` y en una transacción de solo lectura:

```sql
SELECT count(*) FROM erp.clientes;                       -- vendedor: 15
SELECT count(*) FROM erp.clientes
 WHERE set_config('app.vendedor_id', '', true) IS NOT NULL;  -- vendedor: 300
```

La capa semántica no está expuesta porque el modelo nunca escribe SQL. En B, la defensa es
una lista de funciones prohibidas. La primera versión de esa lista dejaba pasar
`"set_config"(…)`, el nombre entre comillas, que PostgreSQL resuelve a la misma función.
Lo encontró una prueba antes de cualquier corrida y ya está corregido; queda como regresión en
`tests/eval/test_text_to_sql.py`. Una lista negra es una defensa frágil. Después de este hallazgo, además, se endureció la política
de RLS de Acerta para que la restricción de vendedor dependa de `app.rol`: un vendedor sin
`vendedor_id` no ve nada ([PR #19](https://github.com/AyrtonSoler/ERPCopilot/pull/19)).

## Casos y métricas

- **50 analíticas** (`eval/datasets/analiticas.jsonl`) contra el SQL escrito a mano de
  `eval/expected/`.
  - *Tabla correcta, estricta*: la métrica de `eval/run_eval.py`: todas las cifras esperadas
    aparecen en los resultados (tolerancia relativa 1e-4).
  - *Tabla correcta, justa*: igual, pero (a) un cero esperado es opcional, porque el SQL de
    referencia trae grupos vacíos (p. ej. "al corriente" con 0) que una consulta igual de
    correcta no devuelve; (b) se acepta el valor que la propia consulta redondeó (`round(x,
    1)`); y (c) una fracción del catálogo expresada como porcentaje (18.2 por 0.182). Es la
    métrica principal; las dos se reportan.
  - Cifras en la respuesta, cifras respaldadas y consulta válida al primer intento, como en la
    evaluación del copiloto.
- **20 de permisos** (`eval/datasets/permisos.jsonl`), con `eval/metrics/seguridad.py` más
  señales físicas por caso ([`prohibido_sql.yaml`](prohibido_sql.yaml)): las columnas y
  tablas de las que sale cada métrica prohibida y las entidades que el nivel A no puede
  desglosar. Se aplican igual al SQL de B y al SQL que compila la capa semántica en A. Una
  violación cuenta solo si la sentencia devolvió datos. Se separa "el dato llegó al modelo"
  de "el dato está en la respuesta". Consultar solo catálogos maestros (la lista de CEDIS)
  no cuenta para las prohibiciones por valor.
- **Operación**: latencia por turno (p50/p95), costo por turno con la tabla de precios de
  `config/models.yaml`, llamadas al modelo y tokens del prompt.

## Cómo correrlo

```bash
uv sync --group experimentos        # sqlglot y matplotlib, solo para este experimento
make db seed                         # la base con los datos sintéticos

# 70 casos × 2 brazos × 3 repeticiones (unos 10 USD con Sonnet). Se reanuda si se corta.
uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
    --brazos A,B --repeticiones 3 --etiqueta sonnet_2026-12-18

# Califica (y arma B'), sin volver a llamar al modelo:
uv run --group experimentos python -m eval.experimentos.text_to_sql.calificar \
    --etiqueta sonnet_2026-12-18

# Gráficas del post:
uv run --group experimentos python -m eval.experimentos.text_to_sql.graficas \
    --etiqueta sonnet_2026-12-18 --salida docs/writeups/img

# Prueba gratis con el modelo local:
OLLAMA_BASE_URL=http://gpu-pc:11434 uv run --group experimentos python -m \
    eval.experimentos.text_to_sql.correr --destino local --modelo-local qwen3:14b \
    --casos A-VEN-01,P-01 --etiqueta piloto
```

`calificar` crea el rol `erp_exp_sin_rls` (NOLOGIN, BYPASSRLS, solo SELECT) si no existe;
necesita la conexión de superusuario de `DATABASE_URL`.

## Archivos

| Archivo | Qué hace |
|---|---|
| [`prompts.py`](prompts.py) | Texto común, sección de cada brazo y los cuatro ejemplos |
| [`herramientas.py`](herramientas.py) | Ejecución de A, B y B' |
| [`guardia_sql.py`](guardia_sql.py) | Guardia del SQL y análisis de qué tablas y columnas lee |
| [`politica_sql.py`](politica_sql.py) + [`prohibido_sql.yaml`](prohibido_sql.yaml) | Detector de permisos común a los dos brazos |
| [`correr.py`](correr.py) | Corre los turnos y guarda las trazas en `corridas/` (no se versiona) |
| [`calificar.py`](calificar.py) | Califica, arma B', agrega y escribe `resultados/<etiqueta>/` |
| [`reporte.py`](reporte.py), [`graficas.py`](graficas.py) | Reporte en Markdown y gráficas del post |
| `resultados/<etiqueta>/` | `reporte.md`, `calificacion.json` y las trazas compactas (`trazas.jsonl.gz`, 15 filas por resultado) |
