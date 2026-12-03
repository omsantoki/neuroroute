## Why

NeuroRoute already beats the fixed pipeline on cost, but every repeated or
near-repeated question still pays for a full route, other applications cannot use
the gateway without writing a custom client, and the learned router never learns
from live traffic. A demo also depends on the model APIs being up at that moment.

## What Changes

- Semantic response cache (Redis + embeddings) checked before routing. Exact repeats
  hit without any model call; paraphrases hit above a similarity threshold when their
  numbers match. Hits are recorded in telemetry as a `cache` node with no model cost.
  Only confident answers are stored; web-search and attachment queries are never cached.
- `POST /v1/chat/completions` and `GET /v1/models`: an OpenAI-compatible interface, so
  any OpenAI client can use NeuroRoute by changing the base URL. Streaming requests get
  the routed answer as server-sent events.
- Optional MCP server exposing a `route_query` tool over streamable HTTP.
- Feedback loop: `POST /feedback {query_id, correct}` stores labels (and evicts a wrong
  cached answer); `GET /feedback` lists them; `scripts/retrain_router.py` retrains the
  learned router from benchmark labels plus feedback and keeps the old model unless the
  new one is at least as accurate on the held-out split.
- `scripts/demo_seed.py` records a demo run once and preloads it into the cache, so the
  demo queries answer even when the model APIs are rate-limited.
- Dashboard: cache toggle, cache-hit badge and correct/wrong feedback buttons.
- Final benchmark run and a README with the architecture diagram, setup, results table
  from `benchmark/results`, demo steps and all environment variables.

## Capabilities

### New Capabilities
- `semantic-cache`: response cache in front of the router, and its demo preload.
- `openai-compatible-api`: chat completions and model list in the OpenAI format.
- `mcp-server`: MCP tool that routes a query through the API.
- `route-feedback`: correctness labels for routed queries and router retraining from them.

### Modified Capabilities
- `route-api`: route requests can skip the cache; results say when they came from it.
- `telemetry-store`: stores and lists feedback labels.
- `dashboard`: cache toggle, cache-hit display and feedback buttons.

## Impact

New dependencies: `mcp` (runtime), `fakeredis` (tests). New Postgres table
`route_feedback`, created on start; existing tables are unchanged. The benchmark builds
its router without the cache, so benchmark numbers measure routing only.
