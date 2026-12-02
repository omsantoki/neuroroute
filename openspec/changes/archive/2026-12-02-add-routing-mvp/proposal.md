## Why

The gateway can call models but cannot route anything yet: there is no query
analysis, no per-query plan, no confidence signal and no escalation. Without an
end-to-end `/route` path we cannot measure cost, latency or accuracy against a
fixed pipeline, which is the core claim of the project. This change delivers the
smallest router that works end to end, so the benchmark change can start
producing numbers.

## What Changes

- Heuristic query analyzer that turns a query (and optional attachment names)
  into a `QueryProfile`: difficulty 1-5, modality, task type, retrieval need and
  tool needs.
- Policy table in `planner/policies.yaml` that maps a profile and a routing mode
  (cheap / balanced / best) to a starting tier, a highest allowed tier and a
  confidence threshold, plus a graph builder that turns one tier attempt into an
  `ExecutionGraph` (parallel samples followed by a confidence check node).
- Async DAG runner that starts every node as soon as its dependencies finish,
  runs independent nodes in parallel, respects a deadline and emits one
  `TelemetryEvent` per node.
- Basic confidence scorer: agreement between two samples (normalized answer
  match, numeric final-answer match and embedding similarity) combined with a
  format check.
- Escalation ladder tier1 -> tier2 -> tier3 that stops once confidence reaches
  the mode threshold, enforces `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS`, and
  passes the previous attempt to the next tier as context.
- Embedding adapter (OpenAI) used by the confidence scorer, with a local lexical
  similarity fallback when embeddings are unavailable.
- Postgres telemetry store that creates its tables on startup and records node
  events and per-query summaries; falls back to an in-memory store when the
  database is unreachable so the API still runs.
- `POST /route {query, mode}` returning a `RouteResult` with the answer, the
  path taken, per-node cost/latency, confidence, escalations and the stop reason.
- `RouteResult` gains an `attempts` list (tier, model, confidence, cost, graph)
  and a `stop_reason` field; `NodeResult` and `TelemetryEvent` are unchanged.

## Capabilities

### New Capabilities
- `query-analysis`: heuristic profiling of incoming queries into a QueryProfile.
- `execution-planning`: policy table and per-attempt execution graph construction.
- `dag-execution`: parallel DAG runner with per-node telemetry and deadline.
- `confidence-scoring`: self-consistency and format-based confidence in 0..1.
- `escalation`: tier ladder with mode thresholds and cost/latency budgets.
- `telemetry-store`: persistence of node events and query summaries.
- `route-api`: the `POST /route` endpoint.

### Modified Capabilities
- `model-adapters`: adds an embedding call contract next to chat completion.

## Impact

- New modules under `neuroroute/analyzer`, `planner`, `executor`, `confidence`,
  `escalation`, `telemetry`, plus `planner/policies.yaml`.
- Modified: `neuroroute/types.py` (RouteResult fields), `neuroroute/api/main.py`
  (route endpoint, lifespan), `neuroroute/executor/adapters/registry.py` and
  `__init__.py` (embedder), `neuroroute/config.py` (policy path setting).
- New runtime dependency on Postgres for telemetry (optional at runtime).
  No new Python packages: asyncpg and SQLAlchemy are already declared.
- Real model calls happen only through `/route`; tests mock every adapter.
