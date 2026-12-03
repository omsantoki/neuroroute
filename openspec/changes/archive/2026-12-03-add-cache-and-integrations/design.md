## Context

`EscalationLadder.route()` (`neuroroute/escalation/ladder.py`) converts attachments,
analyzes the query, optionally asks the learned `TierSuggester` for a start tier, runs
tier attempts and hands the `RouteResult` plus per-node `TelemetryEvent`s to the
recorder. `RouteResult` and `TelemetryEvent` already carry a `cache_hit` flag, and
`neuroroute/cache/` is an empty package. `neuroroute/api/main.py` builds the ladder
lazily (`build_router`) and exposes `/route`, `/route/upload`, `/health` and
`/telemetry/recent`. The benchmark builds its own ladders through `build_router`.
The learned router (`neuroroute/analyzer/learned.py`) is trained from a benchmark
results file only.

## Goals / Non-Goals

**Goals:** cheaper repeats without serving wrong answers; drop-in use from OpenAI
clients and MCP hosts; labels from real use feeding the router; a demo that works
offline from the model APIs; benchmark numbers that still measure routing alone.

**Non-Goals:** authentication and rate limiting for the gateway, token-by-token
streaming (the answer is only known after confidence scoring), OpenAI tool/function
calling, a vector index inside Redis (RediSearch is not in `redis:7-alpine`).

## Decisions

**The cache lives in the ladder, switched on only by the API.** `EscalationLadder`
takes an optional `cache`. After analysis (local, free) and before the learned router
or any attempt, the ladder looks the query up. A hit returns at once with path
`["cache"]`, one `cache` node and `cache_hit=True`, and is recorded like any route. A
miss continues, and a confident result is stored afterwards. `build_router` gets the
cache only from `create_app`; `benchmark/systems.py` calls `build_router` without it,
so benchmark runs never hit the cache. Alternative: a wrapper around the ladder.
Rejected: the wrapper would have to record telemetry itself and could not add the
lookup node to a missed route.

**Lookup order: exact, then semantic.** Entries are keyed by routing mode, because
`cheap` and `best` answers differ. (1) Exact: a SHA-256 of mode plus the normalized
query (lowercase, whitespace collapsed) points at an entry; no model call is made.
(2) Semantic: the query is embedded with `EMBEDDING_MODEL` and compared by cosine
similarity with the stored vectors of that mode; the best entry at or above
`CACHE_SIMILARITY_THRESHOLD` (default 0.95) is used only if both queries contain the
same numbers in the same order. Embeddings of "What is 17% of 240?" and "What is 18%
of 240?" are nearly identical, and the number rule stops the wrong answer from being
served. The lookup embedding is reused by the learned router, so a miss costs no
extra embedding call.

**What is stored.** Only results with `stop_reason == "confident"` and a non-empty
answer, from queries without attachments and without the `web_search` tool (fresh
facts). Entries hold the answer, confidence, the original query id, cost and stop
reason, and expire after `CACHE_TTL_S` (default 7 days). Each mode keeps at most
`CACHE_MAX_ENTRIES` (default 2000) vectors; the oldest are dropped first.

**Redis layout.** `nr:cache:entry:<id>` (JSON, with TTL), `nr:cache:exact:<hash>`
(entry id, same TTL), `nr:cache:vectors:<mode>` (hash of id to float32 bytes) and
`nr:cache:order:<mode>` (sorted set by insert time, for pruning). A semantic lookup
reads one hash and scores it with numpy; at 2000 entries of 1536 floats that is
about 12 MB. Vectors whose entry has expired are removed when they are next matched.
A Redis or embedding failure is logged and treated as a miss; the cache never fails
a route. Tests use an in-memory backend and `fakeredis` for the Redis backend.

**Cost of a hit.** An exact hit costs nothing. A semantic hit costs the lookup
embedding (a few millionths of a dollar), shown on the `cache` node. No model is
called, so the telemetry event has zero model tokens and `cache_hit=True`.

**Skipping the cache.** `POST /route` takes `use_cache` (default true). The OpenAI
endpoint honours `Cache-Control: no-cache`. Uploads never use the cache.

**OpenAI-compatible endpoint.** `POST /v1/chat/completions` accepts the standard body.
`model` picks the mode: `neuroroute-cheap`, `neuroroute-balanced`, `neuroroute-best`;
`neuroroute` and any other name mean `balanced`, so clients with a hard-coded model
name still work. With one user message, the query is its text. With more, the
request comes first, followed by the earlier turns under "Earlier messages, for
context:" (system messages included), so follow-up questions keep their context and
the analyzer profiles the request as it would the bare question. Headers such as
"Current request" were tried first and rejected: "current" is one of the analyzer's
freshness keywords, so every multi-turn request was flagged for web search and never
cached. Content parts of type
`text` are joined; `image_url` parts with `data:` URLs become image attachments;
remote image URLs get a 400 (the gateway does not fetch URLs). `n` above 1 and `tools`
get a 400. `temperature`, `max_tokens` and similar sampling options are accepted and
ignored, because the router picks the models. The response is a `chat.completion`
with `usage` summed from the model nodes and a `neuroroute` field (query id, cost,
confidence, escalations, path, cache hit). With `stream: true` the routed answer is
sent as server-sent events (role chunk, content chunk, final chunk, `[DONE]`).
Errors use OpenAI's `{"error": {...}}` shape. `GET /v1/models` lists the four names.

**MCP server.** `neuroroute/mcp_server.py` uses the `mcp` SDK (FastMCP) over
streamable HTTP and calls the API over HTTP (`NEUROROUTE_API_URL`), so it needs no
model keys. It exposes one tool, `route_query(query, mode)`, which returns the answer
with cost, confidence, escalations and path. It runs as an optional compose service
under the `mcp` profile, so the default `docker compose up` does not need it.

**Feedback.** `POST /feedback {query_id, correct, comment?}` returns 404 for an
unknown query id, otherwise stores the label in a new `route_feedback` table (memory
store: a list). A later label for the same query replaces the earlier one when read.
`correct: false` also evicts the cache entry that would answer that query again.
`GET /feedback?limit=` returns labels joined with the query text, mode, path and
answering tier (the tier of the last `t<k>_` node in the path; none for cache hits).

**Retraining.** `scripts/retrain_router.py` reads a benchmark results file (latest by
default) and the feedback from the API (or a JSON file). Feedback labels: correct at
tier k means k; wrong at tier k below 3 means k+1; wrong at tier 3 means 1 (the same
"unsolved" convention as the benchmark labels). Labels with no tier are skipped.
Feedback items join the train split and override benchmark labels for the same query
text; the held-out test split is unchanged, so test accuracy stays comparable. The new
model replaces `ROUTER_MODEL_PATH` only if its held-out accuracy is at least the
current model's (or with `--force`). The API loads the model at start-up, so it must
be restarted to use a new one. `train()` gains an `extra` parameter for labelled queries.

**Demo seed.** `scripts/demo_seed.py record` routes a fixed list of demo queries
through the API and writes `scripts/demo_run.json`. `scripts/demo_seed.py load` (the
default) writes those answers straight into the cache as exact entries, with no model
or embedding call, so typing a demo query gives a cache hit even with no API quota.
The recorded file is committed.

**Dashboard.** The Live tab gets a "Use cache" checkbox, a "Served from cache" note
with the original query id, and "Correct" / "Wrong" buttons that post feedback. The
telemetry table shows the cache flag. The DAG view already draws path nodes outside
attempts as context nodes, so a hit shows one `cache` node.

## Risks / Trade-offs

- A semantic hit can still be wrong for a paraphrase that changes meaning without
  changing numbers ("is X safe" / "is X unsafe"). → High default threshold, the number
  rule, mode scoping, `use_cache=false`, and `correct: false` evicts the entry.
- Pseudo-streaming gives no tokens until routing is done. → Documented; clients still
  work because the event format is standard.
- Feedback labels are noisy and few. → They only join training; the model is kept
  only when held-out accuracy does not drop.
- Final benchmark costs about $2 in API calls (last full run: $2.11).

## Impact / Blast radius

From `graphify query` for api, runner, escalation and analyzer (`create_app`,
`build_router`, `EscalationLadder.route`, `RouteResult`, `TelemetryEvent`,
`TelemetryStore`, `TierSuggester`, `train`), and `graphify explain` on the
dashboard's `ApiClient`.

Create:
- `neuroroute/cache/semantic.py`: `SemanticCache`, memory and Redis backends
- `neuroroute/api/openai_compat.py`: `/v1/chat/completions`, `/v1/models`
- `neuroroute/mcp_server.py`: MCP `route_query` tool over streamable HTTP
- `scripts/retrain_router.py`: retrain the learned router from benchmark + feedback
- `scripts/demo_seed.py`, `scripts/demo_run.json`: record and preload the demo run
- `tests/test_cache.py`, `tests/test_openai_compat.py`, `tests/test_feedback.py`,
  `tests/test_mcp_server.py`, `tests/test_scripts.py`

Modify:
- `neuroroute/cache/__init__.py`: export the cache
- `neuroroute/escalation/ladder.py`: cache lookup before routing, store after, shared embedding
- `neuroroute/analyzer/learned.py`: suggester accepts a precomputed embedding; `train(extra=)`
- `neuroroute/api/main.py`: wire the cache, `use_cache`, feedback endpoints, include the OpenAI router
- `neuroroute/telemetry/store.py`: `route_feedback` table, `record_feedback`, `feedback`
- `neuroroute/types.py`: `NodeKind.CACHE`, `RouteResult.cached_from`
- `neuroroute/config.py`: cache settings
- `dashboard/data.py`, `dashboard/app.py`: cache toggle, cache-hit note, feedback buttons, cache column
- `tests/test_ladder.py`, `tests/test_learned.py`, `tests/test_route_api.py`,
  `tests/test_store.py`, `tests/test_dashboard_data.py`: cover the changes above
- `tests/conftest.py`: clear the new cache and dashboard env vars between tests
- `scripts/__init__.py`: make the scripts importable by the tests
- `docker-compose.yml`: `mcp` service (profile `mcp`)
- `Dockerfile`: copy `scripts/`
- `pyproject.toml`, `uv.lock`: `mcp`, `fakeredis`
- `.env.example`, `README.md`: settings, architecture, setup, results, demo
- `benchmark/results/`: final run output
