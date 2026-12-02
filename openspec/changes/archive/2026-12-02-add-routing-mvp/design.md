## Context

The foundation change delivered settings, core Pydantic types, async chat
adapters with retry/timeout, a YAML price table and `GET /health`. Nothing
analyses, plans, executes or escalates yet. Motivation: see proposal.md - Why.
Requirements: see the delta specs in this change.

Constraints that shape the approach:
- All configured tiers are OpenAI reasoning models (GPT-5 family). They reject
  `temperature`, so two samples of the same model differ only through the
  model's own sampling. `reasoning_effort` and `max_completion_tokens` are the
  knobs that control cost and latency.
- Model ids live in settings only; the policy file refers to tiers by number.
- Docker may not be running on a developer machine, so the API must work
  without Postgres.
- Tests never reach a provider or a database.

## Goals / Non-Goals

**Goals:**
- One request path: analyze -> plan -> run attempt graph -> score -> stop or escalate.
- Every routing decision visible in the response (profile, attempts, graphs, stop reason).
- Policy, thresholds, prompts and weights editable in YAML without code changes.

**Non-Goals:**
- RAG, tools, vision/audio nodes, LLM verifier, learned router (later change).
  The analyzer already reports `needs_retrieval` and `needs_tools`, but the
  planner ignores them for now.
- Semantic cache, OpenAI-compatible endpoint, streaming.
- Calibrated thresholds: the initial values are hand-set and tuned later on the benchmark.

## Decisions

**Analyzer is pure, rule-based and deterministic.** `analyze(query, attachments)`
extracts a feature dict (length, word count, keyword hits per category, code
fences, digit and operator counts, sub-question count, question type,
attachment modalities) and scores difficulty additively from a base of 1,
then clamps it to 1..5. The feature dict is kept in `QueryProfile.features`
so the learned classifier can train on the same features later.
Alternative: an LLM classifier. Rejected for this change because it adds cost
and latency to every query, which defeats the purpose of routing.

**Policy as YAML validated by Pydantic.** `planner/policies.yaml` holds `modes`
(threshold, tier offset, max tier), `tiers` (model setting name, samples,
prior, expected output tokens, generation options), ordered `rules` (difficulty
range + optional task types -> tier), `prompts` per task type, and the
`confidence` weights. `load_policy()` validates cross-references (rule tiers and
mode max tiers must exist). `Settings.policies_path` can point at another file.
Alternative: a Python dict. Rejected because tuning should not need a code change.

**One graph per tier attempt, not one graph for the whole ladder.** Escalation
depends on runtime confidence, which a static DAG cannot express without
conditional edges. Each attempt is a small DAG: `t{n}_s{i}` LLM sample nodes
(parallel) -> `t{n}_check` node (kind `verifier`, `params.method =
"self_consistency"`). The check node is a real node, so its embedding cost is
recorded as telemetry like any other node, and an LLM verifier can later be a
second check method without changing the runner. Node params carry the system
prompt and generation options, so the JSON graph fully describes the call.

**Runner schedules by dependency, not by layer.** Each node becomes an
`asyncio` task that awaits its dependencies' tasks and then calls the handler
registered for its `NodeKind`. A node starts as soon as its own inputs are
ready, rather than waiting for a whole layer. Exceptions become `NodeResult.error`.
The whole run is wrapped in `asyncio.wait` with the deadline; unfinished tasks
are cancelled and recorded with `error="deadline exceeded"`. A sink callback
receives one `TelemetryEvent` per node.
Alternative: `topological_order()` layers with `gather`. Rejected because a slow
node in one layer would hold back unrelated nodes in the next.

**Confidence = weighted agreement + format.** Agreement between two samples is
`1` if normalized texts are equal or one short answer is contained in the other;
if both answers contain a final number (`Final answer: X`, or the last number),
agreement is `1` or `0` by numeric equality. Otherwise agreement is embedding
cosine similarity rescaled from `[sim_low, sim_high]` to `[0, 1]`. Embeddings
come from a new `OpenAIEmbedder`; if it is missing or fails, a bag-of-words
cosine is used instead. Format score starts at 1 and loses points for
truncation, refusal phrases, missing code (code tasks) or missing digits (math
tasks); an empty answer forces confidence 0. With one usable sample the tier
`prior` replaces agreement. The answer returned is the first sample that passes
the format check.
Alternative: an LLM judge now. Deferred to the verifier change; this keeps
tier-1 attempts at roughly the price of two nano calls.

**Ladder budgets use estimates before, actuals after.** Before each attempt the
ladder estimates `samples x cost(model, prompt_tokens, expected_output_tokens)`
from the price table. Escalation is skipped (stop reason `budget_cost`) when
spend plus the estimate exceeds `MAX_COST_PER_QUERY_USD`. If the planned start
tier does not fit, the ladder starts at the highest lower tier that does; tier 1
always runs. Latency: each attempt gets `deadline = remaining ms`, and no new
attempt starts below `min_attempt_ms` (policy) remaining (stop reason
`budget_latency`). The previous attempt's answer (truncated) and confidence are
added as a message so the next tier can check and correct it. The final answer
is the last attempt with a usable answer.

**Telemetry store behind a small protocol.** `TelemetryStore` has `start`,
`record_events`, `record_route`, `close` and a `backend` name.
`PostgresTelemetryStore` uses SQLAlchemy Core on asyncpg and runs
`metadata.create_all` on start (tables `telemetry_events` and `route_queries`).
`MemoryTelemetryStore` keeps rows in lists. `create_store(settings)` tries
Postgres with a short connect timeout and falls back to memory with a warning.
Write errors are logged, never raised. Events are written once per route
(batch insert) instead of per node, so telemetry adds one round trip rather than one per node.
Alternative: an ORM model layer. Rejected as unnecessary for append-only rows.

**API wiring.** `create_app(router=None, store=None)`. The lifespan starts the
store; the router (`EscalationLadder`) is built lazily on the first `/route`,
so `/health` works without tier models. A missing tier model raises
`ValueError` naming the setting -> HTTP 503. A route whose stop reason is
`error` -> HTTP 502. `/health` gains a `telemetry` field with the backend name.

**Shared OpenAI error mapping.** The mapping from OpenAI SDK exceptions to
`TransientAdapterError` / `AdapterError` moves into a helper in
`openai_adapter.py` so the embedder and the chat adapter classify errors the
same way.

## Risks / Trade-offs

- [Two reasoning-model samples may agree on a wrong answer] -> self-consistency
  is only the first signal; the verifier and hard checks arrive in the next change.
- [Free-text answers phrased differently look like disagreement] -> containment
  rule, embedding similarity, and prompts that ask for the answer first.
- [Hand-set thresholds may escalate too often or too rarely] -> all values are
  in `policies.yaml`; calibration comes after the benchmark.
- [Cost estimates are rough for reasoning models (hidden reasoning tokens)] ->
  `expected_output_tokens` per tier is configurable and actual spend is always
  tracked; the cap check uses actual spend for everything already run.
- [In-memory telemetry fallback loses data on restart] -> `/health` reports the
  backend so it is visible; compose always provides Postgres.

## Migration Plan

Additive. New tables are created on first start. Rollback = revert the commits;
the tables can stay.

## Impact / Blast radius

Derived from `graphify query` on config, types, adapters, telemetry and api, and
`graphify explain` on RouteResult, AdapterRegistry, create_app, Settings, PriceTable.

**Modify:**
- `neuroroute/types.py` - add `AttemptSummary`, `StopReason`; add `attempts` and `stop_reason` to `RouteResult` (only `tests/test_types.py` depends on it, defaults stay compatible).
- `neuroroute/config.py` - add optional `policies_path` setting.
- `neuroroute/executor/adapters/registry.py` - add `embedder()` built from `EMBEDDING_MODEL`.
- `neuroroute/executor/adapters/__init__.py` - export the embedder types.
- `neuroroute/executor/adapters/openai_adapter.py` - extract the shared OpenAI error mapping helper.
- `neuroroute/api/main.py` - lifespan, `POST /route`, telemetry backend in `/health`.
- `neuroroute/telemetry/cost.py` - read only (used through `default_price_table()`); no change expected.
- `.env.example` - document `POLICIES_PATH`.
- `tests/conftest.py` - add `POLICIES_PATH` to the cleaned env vars.
- `tests/test_adapters.py` - added during implementation: embedder and `registry.embedder()` tests belong next to the other adapter tests.

**Create:**
- `neuroroute/analyzer/heuristics.py`
- `neuroroute/planner/policies.yaml`, `neuroroute/planner/policy.py`, `neuroroute/planner/graph_builder.py`
- `neuroroute/executor/runner.py`, `neuroroute/executor/nodes.py`
- `neuroroute/executor/adapters/embeddings.py`
- `neuroroute/confidence/basic.py`
- `neuroroute/escalation/ladder.py`
- `neuroroute/telemetry/store.py`
- `tests/test_analyzer.py`, `tests/test_policy.py`, `tests/test_runner.py`,
  `tests/test_confidence.py`, `tests/test_ladder.py`, `tests/test_store.py`,
  `tests/test_route_api.py`, `tests/fakes.py`
