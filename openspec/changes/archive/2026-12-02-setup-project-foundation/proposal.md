## Why

NeuroRoute needs a runnable foundation before any routing logic can be built: a
Python package with typed core models, a single place to read configuration,
a uniform async interface to model providers, and a way to turn token usage
into dollars. Every later capability (analyzer, planner, executor, confidence,
escalation, benchmark) depends on these pieces, so they come first.

## What Changes

- Add a `uv`-managed Python 3.11 project (`pyproject.toml`) with runtime and dev
  dependencies, ruff and pytest configuration.
- Add the `neuroroute` package skeleton (analyzer, planner, executor, confidence,
  escalation, telemetry, cache, api) with module docstrings.
- Add `neuroroute/config.py`: settings loaded from env / `.env`. Only
  `OPENAI_API_KEY` is required; other providers are optional. Model settings use
  the `provider:model-id` format.
- Add `neuroroute/types.py`: Pydantic models `QueryProfile`, `ExecutionNode`,
  `ExecutionGraph`, `NodeResult`, `TelemetryEvent`, `RouteResult`.
- Add `executor/adapters/`: a base async `LLMAdapter` with timeout, retry with
  exponential backoff and token counting, plus OpenAI, Gemini, Groq and Ollama
  adapters and a registry that skips providers with no key or URL.
- Add `telemetry/prices.yaml` (USD per 1M tokens) and `telemetry/cost.py`.
- Add `api/main.py` with `GET /health`.
- Add `docker-compose.yml` (api, qdrant, redis, postgres) and a `Dockerfile`.
- Add `.env.example`, `README.md`, and tests for config, cost and adapters.

## Capabilities

### New Capabilities
- `runtime-config`: how the gateway reads settings and secrets, and which settings are required or optional.
- `model-adapters`: the uniform async contract for calling a language model provider (timeouts, retries, token usage, provider selection).
- `cost-tracking`: turning token usage into USD cost from an external price table.
- `service-health`: the HTTP health endpoint used by docker compose and operators.

### Modified Capabilities
<!-- none: first change in the repository -->

## Impact

- New code only; the repository was empty apart from tooling files.
- New dependencies: fastapi, uvicorn, pydantic, pydantic-settings, httpx,
  openai, google-genai, groq, qdrant-client, redis, asyncpg, sqlalchemy,
  faster-whisper, sympy, tiktoken, scikit-learn, numpy, pandas, pyyaml,
  streamlit, plotly; dev: pytest, pytest-asyncio, ruff.
- New infrastructure: Qdrant, Redis and Postgres containers via docker compose.
