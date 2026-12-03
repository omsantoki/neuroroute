## 1. Semantic cache

- [x] 1.1 Add cache settings, `NodeKind.CACHE` and `RouteResult.cached_from`
- [x] 1.2 Implement `neuroroute/cache/semantic.py` (exact + semantic lookup, number rule, TTL, pruning, memory and Redis backends); verify in `tests/test_cache.py`
- [x] 1.3 Check the cache in `EscalationLadder.route` before routing, store confident results, share the lookup embedding with the learned router; verify in `tests/test_ladder.py` and `tests/test_learned.py`
- [x] 1.4 Wire the cache in the API with `use_cache`; verify in `tests/test_route_api.py`

## 2. Integrations

- [x] 2.1 Implement `/v1/chat/completions` and `/v1/models`; verify in `tests/test_openai_compat.py`
- [x] 2.2 Implement the MCP server and its compose service; verify in `tests/test_mcp_server.py`
- [x] 2.3 Store feedback, add `POST /feedback` and `GET /feedback`, evict wrong cached answers; verify in `tests/test_store.py` and `tests/test_feedback.py`
- [x] 2.4 Implement `scripts/retrain_router.py` and `train(extra=)`; verify in `tests/test_scripts.py`
- [x] 2.5 Implement `scripts/demo_seed.py` (record, load); verify in `tests/test_scripts.py`
- [x] 2.6 Dashboard: cache toggle, cache-hit note, feedback buttons, cache column; verify in `tests/test_dashboard_data.py`

## 3. Results and docs

- [x] 3.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 3.2 Run the API locally: cache hit on a repeat, OpenAI client call, MCP tool call, feedback round trip (local Redis + Postgres; found and fixed: the multi-turn header "Current request" flagged every OpenAI conversation for web search, so none were cached)
- [x] 3.3 Record the demo run and load it into the cache (7 queries, $0.011; all confident and loaded; a loaded query hits at $0)
- [x] 3.4 Final benchmark run (`20261203T144244Z`, fresh answers with `--no-cache`, 112 held-out items, $2.01 + $0.01 judge; it replaced `20261203T142848Z`, which ran without `QDRANT_URL=http://localhost:6333`, so NeuroRoute's retrieval could not reach Qdrant)
- [x] 3.5 README: architecture diagram, setup, results table from the final run, demo steps, env vars
- [x] 3.6 `docker compose up` from a clean clone works (fresh clone, separate project and ports: health on Postgres, demo seed loaded in the container and served from cache, OpenAI endpoint, dashboard and the `mcp` profile over HTTP)
- [x] 3.7 Run `graphify update .` and confirm the new modules with `graphify explain`
