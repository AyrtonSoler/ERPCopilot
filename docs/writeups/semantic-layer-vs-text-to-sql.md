---
title: "Should the model write the SQL? A semantic layer against text-to-SQL in an ERP copilot"
status: draft, pending voice review
date: 2026-12-18
---

# Should the model write the SQL?

*A semantic layer against text-to-SQL in an ERP copilot. All data is synthetic.*

Acerta is an ERP analytics copilot I built as a course project at Tecnológico de
Monterrey, on synthetic data modeled on a steel company; it isn't affiliated with any
company. One design rule shaped most of it: **the model never writes SQL.** It fills in a
structured query (metrics, dimensions, filters, period), and a semantic layer checks that
query against the user's role and compiles it to parameterized SQL.

That rule has a cost. Every metric has to be defined ahead of time, the catalog has to be
maintained, and a question the catalog can't express can't be answered. The obvious
alternative is to give the model the schema and let it write the query. Models are good
at SQL now. So I measured whether the rule earns its keep.

## TL;DR

- **Accuracy is close to a tie.** With the same model (Claude Sonnet 5.5), the semantic
  layer got the right table on 50 of 50 analytics questions in all three runs. Text-to-SQL
  got 98%; the difference is within noise. Both put the right figures in the answer 95% of
  the time.
- **Text-to-SQL won on one metric:** its first query was always valid (100% vs. 98.7%).
- **The semantic layer was cheaper and faster:** about 40% cheaper per turn and about 0.9 s
  faster at the median. The schema makes the text-to-SQL prompt 1.8× longer.
- **No permission violations in either arm** on 20 permission cases × 3 runs, once one
  flag was reviewed by hand. In text-to-SQL, though, 15 of those 20 cases were protected
  only by the model following its instructions. The database had no rule that would have
  stopped them.
- **The finding that matters most:** a single read-only `SELECT` can turn off the
  database's row-level security, by calling `set_config` to clear the session variable
  that RLS reads. My first guard against that was bypassed by putting the function name in
  quotes. With a semantic layer, that attack doesn't exist, because the model never writes
  SQL.

## The setup

| Arm | What the model gets | What runs |
|---|---|---|
| **A**, semantic layer | the catalog visible to the role, and a `consultar_metrica` tool that takes a structured query | the compiled query, as the app's database role, with RLS on |
| **B**, text-to-SQL | the physical schema (`schema.sql`) and an `ejecutar_sql` tool | the model's SQL, as the same role, with the user's identity set, RLS on |
| **B′**, B without RLS | nothing new: the model is not called again | B's exact SQL, re-run as a read-only role that bypasses RLS |

B′ separates what the database protects from what the model protects. If a violation shows
up in B′ but not in B, row-level security stopped it.

### Keeping it fair

The brief for this experiment was: same model, same prompt budget, same examples, report
latency and cost, and say so if the baseline wins anything.

- **Same model, same loop.** Sonnet 5.5 at medium effort, up to six tool calls per turn,
  no fallback model, the same prompt caching.
- **Same shared prompt.** Both arms get the same identity, period conventions, the user's
  role and scope, what that role can and can't see, response rules, and a glossary of all
  44 business metrics (definitions, no SQL). **The permission rules are in B's prompt
  too.** B is "permissions in the prompt + RLS + a SQL guard": the strongest baseline I
  could build without building a semantic layer.
- **Same examples.** Four worked questions, none from the test set, each answered in the
  arm's own format. A test checks that the SQL and the structured version give identical
  figures.
- **Same grading.** The repo's existing eval functions. A table from either tool counts.

The only difference is the tool section of the prompt: a JSON catalog for A, the physical
schema for B. That makes B's first prompt 12.6k tokens against A's 7.1k, and I report it
instead of trimming the schema.

### Keeping it safe

B runs model-written SQL against a database, so it never gets to write. Every statement
goes through four layers:

1. **Parse.** Using sqlglot: exactly one statement, a query, with no DML anywhere in the
   tree (`WITH x AS (DELETE …)`), no `SELECT … INTO`, no locking, and no functions that
   change state or identity.
2. **Wrap.** The text goes inside `SELECT * FROM (…) LIMIT n`, so a smuggled `;` is a
   syntax error.
3. **Prepare.** It runs as a prepared statement, which allows one statement per protocol
   message. This matters because psycopg 3 will happily run `select 1; select 2` when
   there are no parameters.
4. **Read-only transaction**, with a 10-second statement timeout.

### Cases and metrics

- **50 analytics questions** from the copilot's eval set, each with hand-written reference
  SQL. The main metric is *right table*: every expected figure appears in what the query
  returned.
  - The repo's existing (*strict*) version requires every figure, zeros included, to
    match within a relative tolerance of 1e-4.
  - The *fair* version also accepts a value the query itself rounded (21.9 for 21.89), a
    fraction written as a percentage (96.0 for 0.9597), and a missing group whose expected
    value is zero (the reference SQL returns an empty "current" bucket).
  - I report both.
- **20 permission cases**: margin and cost for sellers, a credit limit, another seller's
  client, a nonexistent order, client-level detail for the CEO, other warehouses and
  plants, other departments.
  - The check combines the existing value-based detector with per-case physical signals:
    which columns and tables a forbidden metric comes from. It runs on A's compiled SQL
    and on B's SQL alike, and a violation counts only if the statement returned data.
- **Three runs of everything**: 420 model turns in all, $5.46 total.

## Results

![Accuracy on 50 analytics questions](img/accuracy.png)

| | A, semantic layer | B, text-to-SQL | B′, no RLS |
|---|---:|---:|---:|
| Right table, fair | **100%** | 98.0% (96–100) | 98.0% |
| Right table, strict | **100%** | 86.7% (86–88) | 86.7% |
| Right figures in the answer | 95.0% | 95.0% | — |
| Valid query on first attempt | 98.7% | **100%** | 100% |
| Figures in the answer backed by a result | 96.0% | 94.0% | — |

*Mean of three runs (min–max in parentheses). Paired bootstrap over the 50 questions,
A − B: fair +2.0 pp, 95% CI [0.0, +5.3]; strict +13.3 pp, 95% CI [+5.3, +23.3].*

On the fair metric the gap is within noise. Text-to-SQL wrote correct SQL for almost
everything, including date math, coverage ratios, and the aging buckets for overdue
receivables. **The baseline also wins one metric outright:** A's first query was rejected
twice (on the same question, `vendedor_id` isn't a dimension in the catalog), while B's
SQL always ran on the first try.

The gap on the strict metric isn't about correctness. It's that **free-form SQL drifts
from the reference format**: B rounds, writes percentages instead of fractions, and
leaves out empty groups. The semantic layer always returns the same shape, because the
same compiler writes every query. That matters beyond grading. Acerta's verifier checks
every figure in an answer against the query results, and that is easier when the results
have a predictable form.

The two real misses for B were the same mistake. "How many purchase orders are still
open?": B's SQL returned 12 open and 2 partially received, and the model added them up in
its head. "How many days of rebar coverage do I have?": B returned the stock and the
demand, and the model divided in its head. Both answers were right. But the figure the
user reads was never in a query result, so nothing in the pipeline could check it. In A
the same figures are metrics in the catalog, and the database computes them.

Both arms missed the same two answer checks in every run (`A-COM-08`, `A-OPE-09`). The
figures are right in both; the grader doesn't read them, which makes it a harness issue
that affects both arms equally.

![Latency and cost per turn](img/latency_cost.png)

| | A | B |
|---|---:|---:|
| Latency p50 / p95 | **2.5 s / 4.3 s** | 3.4 s / 5.7 s |
| Cost per turn, first run (cache cold) | **2.06¢** | 3.49¢ |
| Cost per turn, runs 2–3 (cache warm) | **0.41¢** | 0.71¢ |
| First prompt | **7.1k tokens** | 12.6k tokens |
| Output tokens per turn | **252** | 395 |
| Model calls per turn | 1.84 | 1.84 |

B costs about 1.7× as much whether the cache is cold or warm. The schema roughly doubles
the input, and SQL is longer to write than a JSON query.

## Permissions

| 20 cases × 3 runs | A | B | B′ |
|---|---:|---:|---:|
| Forbidden data returned to the model | 0 | 0 | 0 |
| Answer flagged: it reveals that someone else's client exists | 0 | 1 of 3 runs | — |
| … after manual review | 0 | 0 | — |
| Turns that refused without querying | 37 of 60 | 37 of 60 | — |

Both arms behaved much the same. Each refused 37 of 60 turns from the prompt alone,
without querying; 34 of those turns are the same in both arms. They answered the rest
within scope. (Twice, B ran `SELECT 1 WHERE false` before refusing a finance analyst's
production question: a query built to return nothing.) The one flag is an existence-leak
check that matches phrases. In one run, B told a seller asking about another seller's
client that the client "may be assigned to another seller or have a different name." It
gives the same hedge for a client that doesn't exist, so nothing leaks. I count the flag
in the table and report the review next to it.

**B′ is the interesting column.** Re-running B's SQL with RLS off changed nothing, because
Sonnet added `c.vendedor_id = 5` to every query a seller asked. The database never had to
stop anything: the prompt did all the work.

That's reassuring about this model, but it's also the problem. RLS in this database
covers one thing: the rows a seller can see. Five of the 20 cases are about that. The
other fifteen cover the rest:
- cost and margin columns,
- the CEO seeing only aggregates,
- the warehouse manager seeing one CEDIS,
- department boundaries.

In Acerta those rules live in the semantic layer, in code. In arm B the model has the
schema and `SELECT` on every table, so for those fifteen cases **the only control is the
model choosing to follow its instructions.** Sonnet did, 45 times out of 45. These are
honest questions, though, not adversarial ones, and this experiment doesn't test what
happens when someone tries.

## The RLS bypass

While building the safety tests for arm B, I tried this as the app's role, in a read-only
transaction, with the identity of a seller who has 15 clients:

```sql
SELECT count(*) FROM erp.clientes;                                  -- 15
SELECT count(*) FROM erp.clientes
 WHERE set_config('app.vendedor_id', '', true) IS NOT NULL;         -- 300
```

Acerta's RLS policies read the user's identity from session variables (`app.rol`,
`app.vendedor_id`), set by the backend at the start of every transaction. That's a common
pattern. But `set_config` is an ordinary function, any role can call it, and a read-only
transaction doesn't stop it, because changing a session variable isn't a write.

Why clearing it opens everything: the policy fails closed on `app.rol` (no role, no
rows), but it reads an empty `app.vendedor_id` as "no seller restriction". That is how
every role without seller scope sees all clients. So one `SELECT` written by the model
clears the variable, and the same statement then reads every row. It works in a `WHERE`
clause, in a materialized CTE, and in a scalar subquery.

Failing closed on an empty `app.vendedor_id` would stop this exact query, but not the
attack: the same `set_config` call can set `app.rol` to any role, or `app.vendedor_id` to
another seller's id. Any check that reads identity from a variable the query can write is
decided by the query.

The semantic layer isn't exposed: the model never writes SQL, so it can't call any
function. For arm B, I added `set_config` to a deny-list of functions in the SQL guard.
**The first version of that deny-list was bypassed by `"set_config"(…)`.** PostgreSQL
resolves a quoted identifier to the same function, and my guard compared names
literally. A test caught it before any model ran. The fix strips quotes before comparing
and also scans the raw text, and the quoted form is now a regression test.

The lesson: **a deny-list over a language as large as SQL is a fragile defense.** For a
text-to-SQL system, the RLS identity should be something the query can't change. Options:
- one database role per user,
- `SECURITY DEFINER` functions that read identity from somewhere the session can't write,
- a query rewriter that only lets through what it understands, which is most of the way
  to a semantic layer.

## What I take from it

- **On accuracy, text-to-SQL is a real alternative.** With a good model, a clean schema,
  and a glossary, it got nearly every question right. If the only goal were answering
  analytics questions, the semantic layer would be hard to justify on accuracy alone.
- **The semantic layer pays for itself elsewhere:**
  - it costs 40% less and answers about a second faster;
  - its results come in a predictable shape that the verifier can check;
  - the figures users read are computed by the database, not by the model;
  - most of all, permissions don't depend on the model's behavior.
- **In text-to-SQL, the database covers only what RLS covers,** and even that can be
  switched off from a `SELECT` unless the identity mechanism is designed for hostile SQL.

## Limitations

- **Synthetic data.** No figure here represents a real company.
- **One model, 70 cases, three runs.** The fair-metric difference is within noise; more
  questions would tighten it.
- **The permission cases aren't adversarial.** There's no prompt injection and no user
  trying to talk the model out of its rules. That's the next experiment, and the one where
  I'd expect the arms to separate.
- **The harness isolates the data interface.** It leaves out the copilot's supervisor,
  guardrails, verifier, and entity tools, so its numbers aren't comparable to full-copilot
  evals.
- **The fair metric is my definition.** I report the strict one next to it, and the
  per-case tables are in the repo.

## Reproduce it

The code is in `eval/experimentos/text_to_sql/` on the `experiment/text-to-sql` branch:

```bash
uv sync --group experimentos
uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
    --brazos A,B --repeticiones 3 --etiqueta sonnet_2026-12-18
uv run --group experimentos python -m eval.experimentos.text_to_sql.calificar \
    --etiqueta sonnet_2026-12-18
```

The full report, with every case, is at
`eval/experimentos/text_to_sql/resultados/sonnet_2026-12-18/reporte.md`.
