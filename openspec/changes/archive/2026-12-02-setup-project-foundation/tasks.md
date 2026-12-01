## 1. Project setup

- [x] 1.1 Create `pyproject.toml` with runtime and dev dependencies plus ruff/pytest config, and `.python-version`; verify `uv sync` succeeds
- [x] 1.2 Create the package skeleton (`neuroroute/` subpackages, `benchmark/`, `dashboard/`, `tests/`) with module docstrings; verify `uv run python -c "import neuroroute"` works
- [x] 1.3 Append any missing entries to `.gitignore`; verify `git check-ignore .env CLAUDE.md .claude graphify-out` lists all four

## 2. Configuration and core types

- [x] 2.1 Implement `neuroroute/config.py` (Settings, ModelSpec, get_settings); verify `tests/test_config.py` passes
- [x] 2.2 Implement `neuroroute/types.py` (QueryProfile, ExecutionNode, ExecutionGraph, NodeResult, TelemetryEvent, RouteResult); verify `tests/test_types.py` passes
- [x] 2.3 Write `.env.example` from variable names only (empty values, comments); verify it lists every Settings field

## 3. Adapters

- [x] 3.1 Implement `executor/adapters/base.py` (LLMAdapter, CompletionResult, errors, retry/timeout) and `tokens.py`; verify retry/timeout tests pass
- [x] 3.2 Implement the OpenAI, Gemini, Groq and Ollama adapters with error mapping; verify mocked adapter tests pass
- [x] 3.3 Implement `executor/adapters/registry.py` that skips unconfigured providers; verify registry tests pass

## 4. Cost tracking

- [x] 4.1 Create `telemetry/prices.yaml` for the configured models and `telemetry/cost.py`; verify `tests/test_cost.py` passes

## 5. API and infrastructure

- [x] 5.1 Implement `api/main.py` with `GET /health`; verify `tests/test_health.py` passes
- [x] 5.2 Add `Dockerfile`, `.dockerignore` and `docker-compose.yml` (api, qdrant, redis, postgres); verify `docker compose config` is valid
- [x] 5.3 Write `README.md` (overview, architecture, setup, env vars)

## 6. Verification

- [x] 6.1 Run `uv run pytest -q`, `uv run ruff check . --fix` and `uv run ruff format .`; all must be clean
- [x] 6.2 Run the API (`docker compose up -d`, or uvicorn if Docker is unavailable) and confirm `GET /health` returns 200
