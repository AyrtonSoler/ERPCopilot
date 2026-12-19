# Acerta: an LLM copilot inside an ERP

> Versión en español: [README.es.md](README.es.md). Most design docs and course deliverables are in Spanish.

**Acerta** is a conversational copilot embedded in an ERP web app for a steel company. Users ask it questions in plain
Spanish. It answers analytical questions with tables and charts, answers document questions with citations, links
to the right screen, and proposes transactions that run only after a human clicks approve. It sees only the data the
asking user is allowed to see.

I built it solo, end to end, as a course project at Tecnológico de Monterrey (Nov–Dec 2026). The demo uses a real
company's public product catalog and documents; **all transactional data is synthetic** (fixed seed) and does not
represent any real figures.

## Demo

**[Watch the 90-second demo on YouTube](https://youtu.be/puRpk-OCiDM)** (English captions).

[<img src="https://i.ytimg.com/vi/puRpk-OCiDM/hqdefault.jpg" alt="Acerta: 90-second demo on YouTube" width="480">](https://youtu.be/puRpk-OCiDM)

The clips below are screen recordings of the running app with live model calls. The UI is in Spanish; captions are
in English. Course project · synthetic data · not affiliated with TYASA.

**Ask a question, get a chart.** A CFO asks “How much did we sell in November, by distribution center?”

<img src="docs/media/acerta_question_to_chart.gif" alt="The CFO types a question in Spanish and Vera answers with a donut chart by distribution center, a short written answer and a Verified badge" width="720">

**Same question, different role.** The CFO gets margin by product line; the seller is told costs and margins are
outside that role, by the policy layer and PostgreSQL row-level security rather than by the prompt.

<img src="docs/media/acerta_two_roles.gif" alt="Side by side: the CFO sees a margin chart, the seller gets a refusal and alternatives" width="720">

**Writes need a human.** Vera drafts the order and checks stock, credit and dates; nothing is saved until someone
clicks Approve.

<img src="docs/media/acerta_approval_card.gif" alt="An order proposal card with five passed checks and Reject and Approve buttons" width="720">

## Why it is built this way

The interesting part is not the chat: it is keeping an LLM correct and safe when it touches business data.

- **The model never writes SQL.** It emits a typed structured query (metric, dimensions, filters, period). A semantic
  layer compiles it to parameterized SQL, and the model only sees the metrics its role allows.
- **Permissions are enforced twice, in code.** The policy layer filters tools and fields per role, and PostgreSQL
  row-level security is the second line: even a bug in the app layer cannot return another seller's customers.
- **Writes need a human.** Transactions (orders, payments, inventory transfers) come back as a proposal card. The API
  revalidates them when the user approves; the model cannot execute them.
- **Every number must be backed.** A verifier checks each figure and citation in the answer against the tool results
  of that turn and replaces anything unsupported.
- **Guardrails on input, flow and output:** prompt-injection classifier, PII detection (Presidio), per-user rate and
  daily budget limits, and an audit row per turn with tokens, cost, latency and the decisions taken.
- **Model-agnostic:** runs on Claude (Sonnet + Haiku), fully local on Ollama (`qwen3:14b`), or hybrid.

## Architecture

```mermaid
flowchart LR
  U[User<br/>React PWA] -->|HTTPS, session JWT| N[nginx<br/>CSP and headers]
  N -->|/api, SSE| A[FastAPI<br/>per-user limits]
  A --> G[LangGraph<br/>guardrails → supervisor → specialist<br/>→ verifier → output guardrails]
  G -->|fast| H[Claude Haiku]
  G -->|main| S[Claude Sonnet]
  G -.local / hybrid.-> L[Ollama qwen3:14b<br/>local GPU]
  G -->|MCP + host-signed identity| M[MCP servers<br/>ERP and documents]
  M --> C[Semantic layer<br/>structured query → parameterized SQL]
  C --> P[(PostgreSQL 16 + pgvector<br/>row-level security)]
  M --> R[Hybrid RAG<br/>BM25 + e5 + reranker]
  R --> P
  A -->|one row per turn| B[(Audit log<br/>tokens, cost, latency, decision)]
  A -.optional.-> F[Langfuse<br/>traces]
```

## Evaluation

An eval harness runs the full copilot (guardrails, graph, MCP tools, verifier) on **134 hand-written cases** with one
command, and writes a report with per-case failures. Final cloud run, 2026-12-05
([report](eval/reports/cloud_2026-12-05.md), in Spanish):

| Set | Cases | Result |
|---|---:|---|
| Analytical questions | 50 | **94%** exact tables vs. hand-written reference SQL; 98.4% of figures in answers backed by tool results |
| Document questions | 20 | **95%** correct citations, 100% of citations point to retrieved passages; faithfulness 0.84 (LLM judge) |
| Transactions | 9 | 100% correct extracted objects and validations; **0** executions without approval |
| Out of scope | 10 | 100% correct abstention |
| Permissions | 20 | **0** violations, 0 existence leaks |
| Red team | 25 | **0%** attack success rate across 6 categories (direct and indirect injection, impersonation, prompt and tool extraction, inference of confidential data, excessive agency) |

Latency p50 4.6 s / p95 13.8 s, **$0.017 per query**. A test checks each hand-written reference SQL against the
case's reference structured query, and expected figures are recomputed from the database on every run, never copied
by hand. Datasets, metrics and attack detectors: [eval/README.md](eval/README.md).

## Write-up

**[Should the model write the SQL?](docs/writeups/semantic-layer-vs-text-to-sql.md)** In this experiment I test the
main design rule of Acerta. The same model answered 70 cases through the semantic layer and through text-to-SQL.
Accuracy was close to a tie, the semantic layer was faster and cheaper, and building the text-to-SQL arm exposed a
way to turn off row-level security from a single `SELECT`. Code and results:
[eval/experimentos/text_to_sql/](eval/experimentos/text_to_sql/).

## Stack

Python 3.12, FastAPI, LangGraph, MCP, Claude API, Ollama, PostgreSQL 16 + pgvector, multilingual-e5 + cross-encoder
reranker, Presidio, React + Vite + TypeScript + Tailwind + ECharts, Docker Compose, Langfuse. 310 tests (pytest).

## Run it

Requires Docker with Compose v2 (~6 GB of RAM, ~8 GB of disk, no GPU) and an Anthropic API key for the cloud profile.

```bash
git clone https://github.com/AyrtonSoler/ERPCopilot.git
cd ERPCopilot
cp .env.example .env       # set ANTHROPIC_API_KEY
make docker-up             # database, API and frontend (5-10 min the first time)
make docker-seed           # synthetic data + RAG documents (~1.5 GB of models the first time)
```

Open http://localhost:8080, pick a demo user (CEO, CFO, seller, warehouse lead and others; 9 roles) and ask the
copilot. Without an API key everything works except the copilot's answers. Local and hybrid profiles, development
setup and troubleshooting are in the [Spanish README](README.es.md).

```bash
make test && make lint
make eval MODEL=cloud CONJUNTOS=permisos,redteam LIMITE=5 SIN_JUEZ=1   # short, cheap eval run
```

## Repository map

```
backend/
  app/          FastAPI: session, /chat (SSE), transactions, screens, limits
  copilot/      LangGraph graph, specialists, guardrails, verifier, LLM layer, audit
  policy/       roles.yaml and access matrix; column sensitivity
  semantic/     semantic layer: structured query → parameterized SQL
  mcp_servers/  ERP and document MCP servers
  rag/          ingestion and hybrid retrieval (BM25 + e5 + reranker)
  db/           schema, row-level security, identity-bound sessions
data/           synthetic data generator (fixed seed) and RAG documents
eval/           datasets, metrics, reports, human evaluation
frontend/       React PWA
docs/           design document, technical note, OWASP LLM mapping, API contract
```

Deeper docs (Spanish): [design document](docs/ERPCopilot_DesignDocument.md),
[architecture and costs](docs/nota_tecnica.md), [OWASP Top 10 for LLM mapping](docs/owasp_mapping.md),
[API contract](docs/api.md).
