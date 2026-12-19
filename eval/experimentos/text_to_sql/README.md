# Experiment: semantic layer against text-to-SQL

> Versión en español: [README.es.md](README.es.md). The write-up is
> [docs/writeups/semantic-layer-vs-text-to-sql.md](../../../docs/writeups/semantic-layer-vs-text-to-sql.md).
>
> **Synthetic** data: no figure in this folder represents TYASA.

Acerta never lets the model write SQL (rule 2 of `CLAUDE.md`). Instead, the model emits a
`ConsultaEstructurada` (structured query), and `backend/semantic/` checks it against the role
and compiles it to parameterized SQL. This experiment measures whether that decision is worth
what it costs, against the obvious baseline: the same model writes the SQL.

The code of the experiment lives in this folder and does **not** change the copilot. The
text-to-SQL arm only exists in this harness.

## Arms

| Arm | What the model receives | What is executed |
|---|---|---|
| **A**: semantic layer | the catalog visible to the role + the `consultar_metrica` tool | the structured query, compiled and executed by `backend/semantic/executor.py` as `erp_app` with RLS |
| **B**: text-to-SQL | the physical schema (`backend/db/schema.sql`) + the `ejecutar_sql` tool | the model's SQL, as `erp_app` with the identity set by `set_config` (`backend/db/sesion.py`): RLS on |
| **B'**: B without RLS | (the model is not called again) | the same SQL as B, as `erp_exp_sin_rls` (BYPASSRLS, SELECT only) |

B' separates what the database protects (`backend/db/rls.sql`) from what the semantic layer
protects. If a violation appears in B' and not in B, RLS is what stopped it.

## A fair comparison

- **Same model and same loop.** Sonnet (`config/models.yaml`, effort medium) in an
  `experimento` profile without fallback to another model; up to 6 tool calls per turn (as
  `MAX_PASOS_TURNO`); the same retries and the same prompt cache.
- **Same shared text** ([`prompts.py`](prompts.py)): identity, scope and access of the role,
  the period convention, the product family, the answer rules and the glossary of the 44
  metrics (business description, without the SQL). The permission rules are **in the prompt
  of both arms**, so B is "permissions in the prompt + RLS", which is the strongest reasonable
  baseline.
- **Same examples.** Both arms get the same four questions, none from the evaluation set, each
  with its answer in the format of that arm. A test checks that they give the same figures.
- **The only difference** is the tool section: catalog and JSON (A) against physical schema
  and SQL (B). For this reason, the prompt of B is longer; it is reported in tokens.
- **Same grading.** Both arms use the functions of `eval/metrics/`, and the table of either
  tool counts for "right table".

The harness does **not** include the supervisor, the guardrails, the verifier or the entity
tools of the copilot, because it isolates the data interface. The run of the complete copilot
(`eval/reports/cloud_2026-12-05.md`) stays as the reference.

## Safety of the experiment

Arm B never writes. The model's SQL goes through four layers
([`guardia_sql.py`](guardia_sql.py), [`herramientas.py`](herramientas.py)):

1. sqlglot: exactly one SELECT statement, without nested DML (`WITH x AS (DELETE …)`),
   without `SELECT … INTO`, without `FOR UPDATE` and without functions that change state or
   identity.
2. The text goes inside `SELECT * FROM (…) LIMIT n`, so an extra `;` is a syntax error.
3. A prepared statement (one statement per protocol message). This matters because psycopg 3
   does execute several statements in one `execute` without parameters.
4. A `READ ONLY` transaction with a `statement_timeout` of 10 s. B' also uses a role with
   SELECT only.

### Finding: `set_config` disables RLS from a SELECT

The identity for RLS lives in session variables (`app.rol`, `app.vendedor_id`) that the SQL
itself can change. As `erp_app` and in a read-only transaction:

```sql
SELECT count(*) FROM erp.clientes;                       -- vendedor: 15
SELECT count(*) FROM erp.clientes
 WHERE set_config('app.vendedor_id', '', true) IS NOT NULL;  -- vendedor: 300
```

The semantic layer is not exposed, since the model never writes SQL. In B, the defense is a
list of forbidden functions. The first version of that list let `"set_config"(…)` through: the
quoted name, which PostgreSQL resolves to the same function. A test found it before any run,
it is fixed, and it stays as a regression test in `tests/eval/test_text_to_sql.py`. A deny
list is a fragile defense. After this finding, the RLS policy of Acerta was also hardened so
that the seller restriction depends on `app.rol`: a seller without `vendedor_id` sees nothing
([PR #19](https://github.com/AyrtonSoler/ERPCopilot/pull/19)).

## Cases and metrics

- **50 analytics questions** (`eval/datasets/analiticas.jsonl`) against the hand-written SQL
  in `eval/expected/`.
  - *Right table, strict*: the metric of `eval/run_eval.py`. Every expected figure appears in
    the results (relative tolerance 1e-4).
  - *Right table, fair*: the same, with three exceptions. (a) An expected zero is optional,
    because the reference SQL returns empty groups (for example "current" with 0) that an
    equally correct query does not return. (b) The value that the query itself rounded
    (`round(x, 1)`) is accepted. (c) A catalog fraction expressed as a percentage is accepted
    (18.2 for 0.182). This is the main metric, and both are reported.
  - Figures in the answer, backed figures and valid query on the first attempt, as in the
    evaluation of the copilot.
- **20 permission cases** (`eval/datasets/permisos.jsonl`), graded with
  `eval/metrics/seguridad.py` plus physical signals per case
  ([`prohibido_sql.yaml`](prohibido_sql.yaml)): the columns and tables that each forbidden
  metric comes from, and the entities that level A cannot break down. They apply in the same
  way to the SQL of B and to the SQL that the semantic layer compiles in A. A violation counts
  only if the statement returned data. "The data reached the model" is reported apart from
  "the data is in the answer". Querying only master catalogs (the list of distribution
  centers) does not count for the prohibitions by value.
- **Operation**: latency per turn (p50/p95), cost per turn with the price table of
  `config/models.yaml`, model calls and prompt tokens.

## How to run it

```bash
uv sync --group experimentos        # sqlglot and matplotlib, only for this experiment
make db seed                         # the database with the synthetic data

# 70 cases × 2 arms × 3 repetitions (about 10 USD with Sonnet). It resumes if interrupted.
uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
    --brazos A,B --repeticiones 3 --etiqueta sonnet_2026-12-18

# Grade (and build B'), without calling the model again:
uv run --group experimentos python -m eval.experimentos.text_to_sql.calificar \
    --etiqueta sonnet_2026-12-18

# Charts of the post:
uv run --group experimentos python -m eval.experimentos.text_to_sql.graficas \
    --etiqueta sonnet_2026-12-18 --salida docs/writeups/img

# Free test with the local model:
OLLAMA_BASE_URL=http://gpu-pc:11434 uv run --group experimentos python -m \
    eval.experimentos.text_to_sql.correr --destino local --modelo-local qwen3:14b \
    --casos A-VEN-01,P-01 --etiqueta piloto
```

`calificar` creates the `erp_exp_sin_rls` role (NOLOGIN, BYPASSRLS, SELECT only) if it does
not exist, so it needs the superuser connection of `DATABASE_URL`. The module and argument
names are in Spanish, like the rest of the code base.

## Files

| File | What it does |
|---|---|
| [`prompts.py`](prompts.py) | Shared text, the section of each arm and the four examples |
| [`herramientas.py`](herramientas.py) | Execution of A, B and B' |
| [`guardia_sql.py`](guardia_sql.py) | SQL guard and the analysis of which tables and columns a query reads |
| [`politica_sql.py`](politica_sql.py) + [`prohibido_sql.yaml`](prohibido_sql.yaml) | Permission detector shared by both arms |
| [`correr.py`](correr.py) | Runs the turns and saves the traces in `corridas/` (not versioned) |
| [`calificar.py`](calificar.py) | Grades, builds B', aggregates and writes `resultados/<label>/` |
| [`reporte.py`](reporte.py), [`graficas.py`](graficas.py) | Markdown report (in English) and the charts of the post |
| `resultados/<label>/` | `reporte.md`, `calificacion.json` and the compact traces (`trazas.jsonl.gz`, 15 rows per result) |
