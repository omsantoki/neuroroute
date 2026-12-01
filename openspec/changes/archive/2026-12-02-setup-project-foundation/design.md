## Context

The repository holds only tooling files (`.env`, `.gitignore`, OpenSpec config).
There is no code, so the knowledge graph is empty and this change defines the
shapes that every later change builds on. Motivation: see proposal.md - Why.

Constraints that shape the approach:
- Model names are never hard-coded; they come from `MODEL_*` settings in
  `provider:model-id` form. The account currently uses OpenAI only.
- The tier-1 to tier-3 OpenAI models are reasoning models (GPT-5 family). They
  reject `temperature` and `max_tokens` and take `max_completion_tokens` and
  `reasoning_effort` instead.
- Tests must never reach a real provider.

## Goals / Non-Goals

**Goals:**
- A package layout that matches the CLAUDE.md repo layout.
- One adapter contract so the executor never imports a provider SDK.
- Cost computed from a YAML price table.
- `docker compose up` brings up the API next to Qdrant, Redis and Postgres.

**Non-Goals:**
- Query analysis, planning, execution, confidence or escalation logic.
- Telemetry persistence (Postgres schema arrives with the routing change).
- Embedding, vision and audio adapters (they arrive with RAG and multimodal support).
- Streaming responses.

## Decisions

**Settings with pydantic-settings, model specs parsed lazily.**
`Settings` holds raw strings; `Settings.model_spec(name)` returns a
`ModelSpec(provider, model_id)`. Unknown providers fail when resolved, not at
startup, so an unused bad value does not stop the API. API keys are `SecretStr`,
so `repr()` and `str()` hide them. A cached `get_settings()` gives one instance per
process; tests build `Settings(...)` directly with `_env_file=None`.
Alternative: parsing at load time. Rejected because one typo in an optional
model would stop the whole gateway.

**Retry and timeout live in the base class.**
`LLMAdapter.complete()` wraps the provider-specific `_complete()` in
`asyncio.wait_for` and retries `TransientAdapterError` with exponential backoff
plus jitter (`base_delay * 2**attempt`). Each adapter maps its SDK errors into
`TransientAdapterError` (timeouts, 429, 5xx, connection errors) or
`AdapterError` (everything else). The SDK's own retries are turned off
(`max_retries=0`) so attempts are not multiplied.
Alternative: tenacity. Rejected because it adds a dependency for about 30 lines of code.

**OpenAI adapter uses Chat Completions.** It works for every model in use and
matches the OpenAI-compatible endpoint planned later. For reasoning models
(`gpt-5*`, `o*`) the adapter sends `max_completion_tokens`, drops `temperature`
and passes `reasoning_effort` only when the caller sets it.

**Token counting: provider usage first, then tiktoken, then a character heuristic.**
`count_tokens()` uses tiktoken `o200k_base`. If tiktoken cannot load its
encoding (for example offline), it falls back to `ceil(len(text) / 4)`.

**Gemini, Groq and Ollama adapters.** Gemini uses `google-genai`
(`client.aio.models.generate_content`), Groq uses `AsyncGroq`, and Ollama calls
`POST {OLLAMA_URL}/api/chat` through httpx. The registry builds an adapter only
when its key or URL is set. OpenAI is always built.

**Costs.** `telemetry/prices.yaml` maps a bare model id to
`{input, cached_input, output}` in USD per 1M tokens. `compute_cost()` strips the
provider prefix and returns a `CostBreakdown(usd, priced)`, so an unpriced
model costs 0 and is flagged instead of failing.

**Core types.** Pydantic v2 models in `neuroroute/types.py`. `ExecutionGraph` is
a list of `ExecutionNode` with `depends_on` edges. A validator rejects unknown
dependency ids and cycles, so planners cannot emit a malformed DAG.

**Container image.** One `Dockerfile` (python:3.11-slim plus uv) serves the API now
and the dashboard later. Compose reads `.env` through `env_file` and overrides
infrastructure URLs with service names.

## Impact / Blast radius

First change in an empty repository, so the blast radius is the new files only.
No existing files are modified, except that `.gitignore` gets entries appended if any are missing.

Create:
- `pyproject.toml`, `uv.lock`, `.python-version`
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`
- `.env.example`, `README.md`
- `neuroroute/__init__.py`, `neuroroute/config.py`, `neuroroute/types.py`
- `neuroroute/analyzer/__init__.py`, `neuroroute/planner/__init__.py`,
  `neuroroute/confidence/__init__.py`, `neuroroute/escalation/__init__.py`,
  `neuroroute/cache/__init__.py`
- `neuroroute/executor/__init__.py`, `neuroroute/executor/adapters/__init__.py`,
  `neuroroute/executor/adapters/base.py`, `neuroroute/executor/adapters/openai_adapter.py`,
  `neuroroute/executor/adapters/gemini_adapter.py`, `neuroroute/executor/adapters/groq_adapter.py`,
  `neuroroute/executor/adapters/ollama_adapter.py`, `neuroroute/executor/adapters/registry.py`,
  `neuroroute/executor/adapters/tokens.py`
- `neuroroute/telemetry/__init__.py`, `neuroroute/telemetry/prices.yaml`, `neuroroute/telemetry/cost.py`
- `neuroroute/api/__init__.py`, `neuroroute/api/main.py`
- `benchmark/__init__.py`, `dashboard/__init__.py`
- `tests/__init__.py`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_cost.py`,
  `tests/test_adapters.py`, `tests/test_types.py`, `tests/test_health.py`

Modify:
- `.gitignore`: append only missing entries, and never remove existing ones.

## Risks / Trade-offs

- [Prices drift or are wrong] → Prices sit in one YAML file with a source note and
  a `verified` date. Unknown models are flagged, not silently mispriced.
- [Reasoning models spend hidden reasoning tokens] → The adapter reports the
  provider's `completion_tokens`, which include reasoning tokens, so cost stays
  correct. Callers can lower `reasoning_effort`.
- [faster-whisper makes the image large] → Accepted for now, since audio arrives in a later change.
- [tiktoken needs a network download on first use] → It falls back to the character
  heuristic, so tests and offline runs still work.

## Migration Plan

Not applicable, because this is the first change. Rollback means deleting the files.
