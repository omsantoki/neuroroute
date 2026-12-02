## 1. Types, settings and adapters

- [x] 1.1 Add `StopReason`, `AttemptSummary`, `RouteResult.attempts` and `RouteResult.stop_reason` in `types.py`; verify `tests/test_types.py` still passes
- [x] 1.2 Add optional `policies_path` setting, document `POLICIES_PATH` in `.env.example` and the conftest env list; verify `test_env_example_lists_every_setting` passes
- [x] 1.3 Extract the OpenAI error mapping helper and add `OpenAIEmbedder` plus `AdapterRegistry.embedder()`; verify with mocked-client tests for embedding and for "no embedding model -> None"

## 2. Analyzer

- [x] 2.1 Implement `analyzer/heuristics.py` (features, difficulty, task type, modality, retrieval, tools); verify the greeting, proof, arithmetic, code block, image and documentation cases in `tests/test_analyzer.py`

## 3. Planner

- [x] 3.1 Write `planner/policies.yaml` and `planner/policy.py` (Pydantic models, cross-reference validation, rule matching, mode offsets and caps); verify mode/rule mapping and invalid-policy tests in `tests/test_policy.py`
- [x] 3.2 Implement `planner/graph_builder.py` building one attempt graph per tier with model ids from settings; verify the sample/check node shape and JSON round-trip tests

## 4. Execution and confidence

- [x] 4.1 Implement `executor/runner.py` (dependency scheduling, error containment, deadline, telemetry sink); verify parallelism, ordering, failure, deadline and one-event-per-node tests in `tests/test_runner.py`
- [x] 4.2 Implement `confidence/basic.py` (normalization, numeric agreement, containment, embedding/lexical similarity, format check, combiner); verify the spec scenarios in `tests/test_confidence.py`
- [x] 4.3 Implement `executor/nodes.py` with the LLM sample handler (prompt, options, cost) and the self-consistency check handler; verify cost and prompt-context tests with a fake adapter

## 5. Escalation

- [x] 5.1 Implement `escalation/ladder.py` (start tier, threshold stop, cost estimate and cap, latency deadline, previous-attempt context, error fallback, RouteResult assembly); verify stop-when-confident, escalation, max tier, cost cap, latency cap, context and all-fail tests in `tests/test_ladder.py`

## 6. Telemetry and API

- [x] 6.1 Implement `telemetry/store.py` (protocol, Postgres store with `create_all`, memory store, fallback factory); verify memory store and unreachable-database fallback in `tests/test_store.py`
- [x] 6.2 Add `POST /route`, lifespan store start/stop and telemetry backend in `/health`; verify 200, 422, 502, 503 and no-secret tests in `tests/test_route_api.py`

## 7. Verify and record

- [x] 7.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 7.2 Start the API and send one real `/route` request per mode; verify the response has a path, costs and a stop reason
- [x] 7.3 Run `graphify update .` and confirm the new modules with `graphify explain`
