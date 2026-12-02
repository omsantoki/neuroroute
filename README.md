# NeuroRoute

A self-optimizing AI inference gateway. For every query, NeuroRoute estimates
how hard it is, builds a per-query execution graph (which model, retrieval,
tools, vision/audio, verifier), runs it, checks confidence, and either returns
the answer or escalates to a stronger path. The goal is to beat a fixed
"always use the big model" pipeline on cost and latency without losing accuracy.

> Status: foundation in place (config, core types, model adapters, cost
> tracking, health endpoint, docker compose). Routing, benchmark and dashboard
> are built on top of this.

## Architecture

```mermaid
flowchart LR
    Q[Query] --> C{Semantic cache}
    C -- hit --> R[Response]
    C -- miss --> A[Analyzer<br/>heuristics + classifier]
    A -->|QueryProfile| P[Planner<br/>policy table]
    P -->|ExecutionGraph| E[Executor<br/>DAG runner]
    E --> M[Model adapters<br/>tier1 / tier2 / tier3]
    E --> T[RAG / tools / vision / audio]
    E --> V[Confidence<br/>consistency, verifier, hard checks]
    V -- confident --> R
    V -- low --> X[Escalation ladder<br/>budget + latency caps]
    X --> P
    E -. per-node events .-> TL[(Telemetry<br/>Postgres)]
```

| Package | Responsibility |
|---|---|
| `neuroroute/analyzer` | Turns a query into a `QueryProfile` (difficulty 1-5, modality, task type, retrieval/tool needs) |
| `neuroroute/planner` | Maps the profile to an `ExecutionGraph` (a JSON DAG) using a policy table |
| `neuroroute/executor` | Runs the DAG; `executor/adapters/` wraps every model provider behind one async interface |
| `neuroroute/confidence` | Scores answers 0..1 (self-consistency, verifier model, hard checks) |
| `neuroroute/escalation` | Tier ladder, per-query cost/latency budgets, `cheap` / `balanced` / `best` modes |
| `neuroroute/telemetry` | Price table (`prices.yaml`), cost calculation, per-node event logging |
| `neuroroute/cache` | Semantic response cache checked before routing |
| `neuroroute/api` | FastAPI app (`/health`, routing and OpenAI-compatible endpoints) |
| `benchmark/` | Datasets, fixed-pipeline baselines, evaluation runner, reports |
| `dashboard/` | Streamlit app for live routing and benchmark comparisons |

### Model adapters

All model calls go through `neuroroute/executor/adapters/`. Every adapter is
async and shares the same behaviour from `LLMAdapter`:

- a per-call timeout (`ADAPTER_TIMEOUT_S`)
- retry with exponential backoff and jitter for transient failures (timeouts,
  429, 5xx, connection errors); invalid requests are not retried
- token usage from the provider, or a local tiktoken estimate when the provider
  does not return it

Providers: OpenAI (always on), plus Gemini, Groq and Ollama, which are enabled
only when their key or URL is set.

### Cost tracking

Prices live in `neuroroute/telemetry/prices.yaml` (USD per 1M tokens) and are
never hard-coded. A model missing from the table is priced at 0 and flagged
`priced: false`, so execution never fails on a missing price.

## Setup

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker.

```bash
cp .env.example .env          # then fill in OPENAI_API_KEY and the MODEL_* lines
uv sync                       # install dependencies
uv run pytest -q              # run the tests (no network calls)
```

Run everything with Docker:

```bash
docker compose up -d --build
curl http://localhost:8000/health
open http://localhost:8501     # dashboard
```

Or run only the API locally:

```bash
uv run uvicorn neuroroute.api.main:app --reload
```

## Configuration

All settings are read from the environment or `.env` (see `.env.example`).
Only `OPENAI_API_KEY` is required for the gateway to start. Model settings have
no built-in defaults and use the form `provider:model-id`. Providers are
`openai`, `gemini`, `groq` and `ollama`; a value with no prefix means `openai`.

| Variable | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | yes | OpenAI access for all default tiers |
| `MODEL_TIER1` | for routing | Cheapest model, tried first |
| `MODEL_TIER2` | for routing | Mid-size model |
| `MODEL_TIER3` | for routing | Flagship model for the hardest queries |
| `MODEL_VERIFIER` | for routing | Small model that grades answers |
| `MODEL_VISION` | for images | Vision-capable model |
| `EMBEDDING_MODEL` | for RAG/cache | Embedding model |
| `GROQ_API_KEY` | no | Enables `groq:` models |
| `GEMINI_API_KEY` | no | Enables `gemini:` models |
| `OLLAMA_URL` | no | Enables `ollama:` models (e.g. `http://host.docker.internal:11434`) |
| `TAVILY_API_KEY` | no | Enables the web search tool |
| `QDRANT_URL` | no | Vector store (default `http://localhost:6333`) |
| `REDIS_URL` | no | Cache and rate limiting (default `redis://localhost:6379/0`) |
| `DATABASE_URL` | no | Telemetry store (default local Postgres) |
| `MAX_COST_PER_QUERY_USD` | no | Hard spend cap per query (default `0.05`) |
| `MAX_LATENCY_MS` | no | Hard latency cap per query (default `30000`) |
| `ADAPTER_TIMEOUT_S` | no | Per-call timeout (default `60`) |
| `ADAPTER_MAX_ATTEMPTS` | no | Attempts per call including the first (default `3`) |
| `NEUROROUTE_API_URL` | no | API address used by the dashboard (default `http://localhost:8000`) |
| `DASHBOARD_PORT` | no | Host port for the dashboard in docker compose (default `8501`) |

Empty values are treated as unset. API keys are stored as secrets and never
appear in logs, `repr()` output or API responses.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness, version, configured model per tier, enabled providers |
| `POST` | `/route` | `{query, mode}` -> answer, path, per-node cost/latency/confidence, escalations |
| `POST` | `/route/upload` | Multipart form: `query`, `mode`, `files` (image, audio or PDF) |
| `GET` | `/telemetry/recent?limit=50` | Most recent routed queries with their node events |

Attachments are turned into text before routing: images are described by
`MODEL_VISION`, audio is transcribed locally with faster-whisper and PDFs have
their text layer extracted locally (scanned PDFs without text are skipped with a note).

## Dashboard

A Streamlit app in `dashboard/` that talks to the API over HTTP; it needs no API keys.

```bash
docker compose up -d dashboard           # http://localhost:8501
# or, with the API already running locally:
uv run streamlit run dashboard/app.py
```

- **Live**: send a query (with optional attachments) in `cheap`, `balanced` or
  `best` mode and see the answer, the execution graph that ran (escalations are
  dashed orange edges) and the cost, latency and confidence of every node.
- **Benchmark**: the newest `benchmark/results/*.json`: headline cards against
  `fixed_large`, cost vs accuracy with the Pareto front, p50/p95 latency,
  escalation rate and accuracy per category, for all items or the held-out split.
- **Telemetry**: recent routed queries and an estimate of the cost saved against
  always using the tier 3 model (each query's first answer sample re-priced at
  tier 3 rates).

## Development

```bash
uv run pytest -q
uv run ruff check . --fix
uv run ruff format .
```

Specs for each change live in `openspec/`.
