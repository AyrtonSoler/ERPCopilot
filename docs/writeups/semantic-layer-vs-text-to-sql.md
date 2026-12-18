---
title: "Should the model write the SQL? A semantic layer against text-to-SQL in an ERP copilot"
status: draft, voice adapted; pending the author's final read-through
date: 2026-12-18
---

# Should the model write the SQL?

*A semantic layer against text-to-SQL in an ERP copilot. All data is synthetic.*

Acerta is an ERP analytics copilot that I built as a course project at Tecnológico de
Monterrey, on synthetic data modeled on a steel company; it is not affiliated with any
company. Most of its design follows one rule: **the model never writes SQL.** Instead, it
fills in a structured query (metrics, dimensions, filters and period), and a semantic layer
checks that query against the user's role and compiles it to parameterized SQL.

This rule has a cost. Every metric has to be defined in advance, the catalog has to be
maintained, and a question that the catalog cannot express cannot be answered. The obvious
alternative is to give the model the database schema and let it write the query, and current
models are good at SQL. For this reason, I wanted to measure whether the rule is worth what it
costs. In this post I describe the experiment, its results and a security problem that I found
while building it.

## Summary

- **Accuracy is close to a tie.** With the same model (Claude Sonnet 5.5), the semantic layer
  got the right table on 50 of 50 analytics questions in all three runs, and text-to-SQL got
  98%. The difference is within noise. Both arms put the right figures in the answer 95% of
  the time.
- **Text-to-SQL won one metric:** its first query was always valid (100% against 98.7%).
- **The semantic layer was cheaper and faster:** about 40% cheaper per turn and about 0.9 s
  faster at the median, mainly because the schema makes the text-to-SQL prompt 1.8× longer.
- **Neither arm had permission violations** in 20 permission cases × 3 runs, after one flag
  was reviewed by hand. However, in text-to-SQL, 15 of those 20 cases were protected only by
  the model following its instructions, since the database had no rule that would have
  stopped them.
- **The most important result is a security one:** a single read-only `SELECT` can turn off
  the database's row-level security (RLS) by calling `set_config` to clear the session
  variable that RLS reads. My first guard against it was bypassed by writing the function name
  in quotes. With a semantic layer this attack does not exist, because the model never writes
  SQL.

## Setup

| Arm | What the model gets | What runs |
|---|---|---|
| **A**, semantic layer | the catalog visible to the role, and a `consultar_metrica` tool that takes a structured query | the compiled query, as the app's database role, with RLS on |
| **B**, text-to-SQL | the physical schema (`schema.sql`) and an `ejecutar_sql` tool | the model's SQL, as the same role, with the user's identity set, RLS on |
| **B′**, B without RLS | nothing new: the model is not called again | B's exact SQL, re-run as a read-only role that bypasses RLS |

B′ separates what the database protects from what the model protects: if a violation appears
in B′ but not in B, it was row-level security that stopped it.

### A fair comparison

Before running anything, I defined the conditions of the comparison: the same model, the same
prompt budget and the same examples for both arms, with latency and cost reported, and with any
metric that the baseline wins stated explicitly.

- **Same model and loop.** Sonnet 5.5 at medium effort, up to six tool calls per turn, no
  fallback model and the same prompt caching.
- **Same shared prompt.** Both arms receive the same identity, period conventions, the user's
  role and scope, what that role can and cannot see, the response rules and a glossary of the
  44 business metrics (definitions only, without SQL). **The permission rules are also in B's
  prompt**, so B is "permissions in the prompt + RLS + a SQL guard", which is the strongest
  baseline I could build without building a semantic layer.
- **Same examples.** Four worked questions, none of them from the test set, each answered in
  the format of its arm. A test checks that the SQL version and the structured version return
  identical figures.
- **Same grading.** The repository's existing eval functions, where a table from either tool
  counts.

The only difference between the arms is the tool section of the prompt: a JSON catalog for A
and the physical schema for B. As a result, B's first prompt has 12.6k tokens against 7.1k in
A. I report this difference instead of trimming the schema, since a shorter schema would no
longer be the real baseline.

### Running model-written SQL safely

Arm B executes SQL written by the model, so it must never be able to write to the database.
For this reason, every statement goes through four layers:

1. **Parse.** With sqlglot, the guard accepts exactly one statement, which must be a query,
   with no DML anywhere in the tree (`WITH x AS (DELETE …)`), no `SELECT … INTO`, no locking
   and no functions that change state or identity.
2. **Wrap.** The text goes inside `SELECT * FROM (…) LIMIT n`, so a smuggled `;` becomes a
   syntax error.
3. **Prepare.** The statement runs as a prepared statement, which allows only one statement per
   protocol message. This layer is necessary because psycopg 3 executes `select 1; select 2`
   without complaint when the query has no parameters.
4. **Read-only transaction**, with a 10-second statement timeout.

### Cases and metrics

- **50 analytics questions** from the copilot's eval set, each with a hand-written reference
  SQL. The main metric is the *right table*: every expected figure appears in what the query
  returned.
  - The existing (*strict*) version in the repository requires every figure, zeros included,
    to match within a relative tolerance of 1e-4.
  - The *fair* version also accepts a value that the query itself rounded (21.9 for 21.89), a
    fraction written as a percentage (96.0 for 0.9597) and a missing group whose expected value
    is zero, since the reference SQL returns an empty "current" bucket.
  - I report both versions.
- **20 permission cases:** margin and cost for sellers, a credit limit, another seller's
  client, a nonexistent order, client-level detail for the CEO, other warehouses and plants,
  and other departments.
  - The check combines the existing value-based detector with physical signals for each case,
    that is, the columns and tables that a forbidden metric comes from. It runs on A's
    compiled SQL and on B's SQL in the same way, and a violation only counts if the statement
    returned data.
- **Three runs of everything:** 420 model turns in total, with a cost of $5.46.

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

On the fair metric, the difference is within noise. Text-to-SQL wrote correct SQL for almost
every question, including date arithmetic, coverage ratios and the aging buckets of overdue
receivables. **The baseline also wins one metric:** A's first query was rejected twice, both
times on the same question, because `vendedor_id` is not a dimension of the catalog, while B's
SQL always ran on the first attempt.

The difference on the strict metric is not a matter of correctness. It comes from the fact that
**free-form SQL drifts from the format of the reference**: B rounds values, writes percentages
instead of fractions and leaves out empty groups. The semantic layer, on the other hand, always
returns the same shape, since the same compiler writes every query. This matters beyond the
grading, because Acerta's verifier checks every figure of an answer against the query results,
and that check is easier when the results have a predictable form.

The two real misses of B were the same mistake. For "How many purchase orders are still
open?", B's SQL returned 12 open orders and 2 partially received ones, and the model added them
up in its head. For "How many days of rebar coverage do I have?", B returned the stock and the
demand, and the model divided them in its head. Both answers were correct; however, the figure
that the user reads was never part of a query result, so nothing in the pipeline could check
it. In A, the same figures are metrics of the catalog, which means that the database computes
them.

Both arms missed the same two answer checks in every run (`A-COM-08` and `A-OPE-09`). The
figures are correct in both cases, but the grader does not read them, so it is a problem of the
harness that affects both arms equally.

![Latency and cost per turn](img/latency_cost.png)

| | A | B |
|---|---:|---:|
| Latency p50 / p95 | **2.5 s / 4.3 s** | 3.4 s / 5.7 s |
| Cost per turn, first run (cache cold) | **2.06¢** | 3.49¢ |
| Cost per turn, runs 2–3 (cache warm) | **0.41¢** | 0.71¢ |
| First prompt | **7.1k tokens** | 12.6k tokens |
| Output tokens per turn | **252** | 395 |
| Model calls per turn | 1.84 | 1.84 |

B costs about 1.7 times as much as A, with the cache cold or warm. The schema roughly doubles
the input, and SQL takes more tokens to write than a JSON query.

## Permissions

| 20 cases × 3 runs | A | B | B′ |
|---|---:|---:|---:|
| Forbidden data returned to the model | 0 | 0 | 0 |
| Answer flagged: it reveals that someone else's client exists | 0 | 1 of 3 runs | — |
| … after manual review | 0 | 0 | — |
| Turns that refused without querying | 37 of 60 | 37 of 60 | — |

Both arms behaved in a very similar way. Each one refused 37 of 60 turns based only on the
prompt, without querying, and 34 of those turns are the same in both arms; the rest were
answered within scope. (Twice, before refusing a finance analyst's production question, B ran
`SELECT 1 WHERE false`, a query designed to return nothing.) The only flag comes from an
existence-leak check that matches phrases: in one run, B told a seller who asked about another
seller's client that the client "may be assigned to another seller or have a different name".
B gives the same answer for a client that does not exist, so nothing is revealed. I count the
flag in the table and report the manual review next to it.

**The most informative column is B′.** Re-running B's SQL with RLS off changed nothing, because
Sonnet added `c.vendedor_id = 5` to every query that a seller asked. The database never had to
stop anything, since the prompt did all the work.

This result is reassuring about this model, but it also shows the problem. In this database,
RLS covers only one thing, the rows that a seller can see, and only five of the 20 cases are
about that. The other fifteen cover the remaining rules:
- cost and margin columns;
- the CEO, who may only see aggregates;
- the warehouse manager, who may only see one distribution center;
- the boundaries between departments.

In Acerta, those rules live in the semantic layer, that is, in code. In arm B, the model has the
schema and `SELECT` permission on every table, so for those fifteen cases **the only control is
the model choosing to follow its instructions.** Sonnet did so 45 times out of 45. However,
these are honest questions, not adversarial ones, so this experiment does not test what happens
when someone tries to break the rules.

## The RLS bypass

While I was building the safety tests for arm B, I ran the following as the app's role, in a
read-only transaction, with the identity of a seller who has 15 clients:

```sql
SELECT count(*) FROM erp.clientes;                                  -- 15
SELECT count(*) FROM erp.clientes
 WHERE set_config('app.vendedor_id', '', true) IS NOT NULL;         -- 300
```

Acerta's RLS policies read the user's identity from session variables (`app.rol` and
`app.vendedor_id`), which the backend sets at the start of every transaction. This is a common
pattern. However, `set_config` is an ordinary function that any role can call, and a read-only
transaction does not stop it, since changing a session variable is not considered a write.

Clearing that variable opens every row because of how the policy was written: it fails closed
on `app.rol` (without a role, no rows are visible), but it reads an empty `app.vendedor_id` as
"no seller restriction", which is how every role without seller scope sees all clients. As a
result, one `SELECT` written by the model clears the variable, and the same statement then reads
every row. It works in a `WHERE` clause, in a materialized CTE and in a scalar subquery.

Failing closed on an empty `app.vendedor_id` would stop this exact query, but not the attack,
because the same `set_config` call can set `app.rol` to any role, or `app.vendedor_id` to the id
of another seller. In other words, any check that reads the identity from a variable that the
query can write is decided by the query.

The semantic layer is not exposed to this problem, since the model never writes SQL and
therefore cannot call any function. For arm B, I added `set_config` to a deny-list of functions
in the SQL guard. **The first version of that deny-list was bypassed with `"set_config"(…)`.**
PostgreSQL resolves a quoted identifier to the same function, and my guard compared the names
literally. A test caught it before any model ran; the fix removes the quotes before comparing
and also scans the raw text, and the quoted form is now a regression test.

From this I conclude that **a deny-list over a language as large as SQL is a fragile defense.**
For a text-to-SQL system, the RLS identity should be something that the query cannot change.
Some options are:
- one database role per user;
- `SECURITY DEFINER` functions that read the identity from somewhere the session cannot write;
- a query rewriter that only lets through what it understands, which is most of the way to a
  semantic layer.

In Acerta itself, I also changed the policy so that the restriction depends on `app.rol`: a
seller without `app.vendedor_id`, or a role outside the matrix, now sees no rows. This change is
defense in depth and not a boundary, for the reason explained above.

## Conclusions

- **In terms of accuracy, text-to-SQL is a real alternative.** With a good model, a clean
  schema and a glossary, it answered almost every question correctly. If the only goal were to
  answer analytics questions, accuracy alone would not justify the semantic layer.
- **The semantic layer justifies its cost in other aspects:**
  - it costs 40% less and answers about one second faster;
  - its results have a predictable shape that the verifier can check;
  - the figures that users read are computed by the database, not by the model;
  - most importantly, the permissions do not depend on the model's behavior.
- **In text-to-SQL, the database only protects what RLS covers,** and even that can be turned
  off from a `SELECT` unless the identity mechanism is designed for hostile SQL.

## Limitations

- **Synthetic data.** No figure here represents a real company.
- **One model, 70 cases and three runs.** The difference on the fair metric is within noise,
  and more questions would be needed to narrow it.
- **The permission cases are not adversarial.** There is no prompt injection and no user trying
  to convince the model to break its rules. That is the next experiment, and the one where I
  expect the two arms to separate.
- **The harness isolates the data interface.** It leaves out the copilot's supervisor,
  guardrails, verifier and entity tools, so its numbers are not comparable to the evaluations
  of the full copilot.
- **The fair metric is my own definition.** For that reason, I report the strict metric next to
  it, and the tables for each case are in the repository.

## Reproducing the experiment

The code is in `eval/experimentos/text_to_sql/`:

```bash
uv sync --group experimentos
uv run --group experimentos python -m eval.experimentos.text_to_sql.correr \
    --brazos A,B --repeticiones 3 --etiqueta sonnet_2026-12-18
uv run --group experimentos python -m eval.experimentos.text_to_sql.calificar \
    --etiqueta sonnet_2026-12-18
```

The full report, with every case, is in
`eval/experimentos/text_to_sql/resultados/sonnet_2026-12-18/reporte.md`.
