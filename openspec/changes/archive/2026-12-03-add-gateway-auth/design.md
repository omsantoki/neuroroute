## Context

`create_app` (`neuroroute/api/main.py`) serves `/route`, `/route/upload`, `/v1/*`,
`/feedback` and `/telemetry/recent`. Clients: `dashboard/data.py` (`ApiClient`),
`neuroroute/mcp_server.py` (`build_server`), `scripts/demo_seed.py` (`record`) and
`scripts/retrain_router.py` (`fetch_feedback`). OpenAI SDKs send
`Authorization: Bearer <api_key>` on every request.

## Goals / Non-Goals

**Goals:** one shared key that keeps strangers from spending the OpenAI key; OpenAI
clients work by passing the gateway key as their `api_key`; no change when unset.

**Non-Goals:** per-user keys, quotas or rate limiting, TLS (put a reverse proxy in
front for that).

## Decisions

**One middleware, one setting.** `Settings.gateway_api_key` (secret). An HTTP
middleware checks every request except `/health` (Docker healthcheck), `/docs`,
`/redoc` and `/openapi.json` (schema only). It accepts `Authorization: Bearer <key>`
or `X-API-Key: <key>` and compares with `hmac.compare_digest`. Failures get 401 with
`WWW-Authenticate: Bearer`; under `/v1/` the body is OpenAI's error shape (`code:
invalid_api_key`) so SDKs raise `AuthenticationError`. If settings cannot load, the
middleware lets the request through to the existing error handling (as `/health` does
today); it never grants access when a key is configured and loaded.

**Clients read the same variable.** `neuroroute/api/auth.py` holds `client_headers()`,
which turns `GATEWAY_API_KEY` from the environment into a Bearer header (empty when
unset). The dashboard, the MCP server and both scripts use it. Compose passes
`GATEWAY_API_KEY` to the dashboard and MCP services from `.env` (the API already reads
`.env`).

**The key never appears in output.** It is a `SecretStr`, not logged, and 401 bodies
do not echo what was sent.

## Risks / Trade-offs

- A shared key cannot be revoked per caller. → Rotate it by changing `.env` and
  restarting; per-user keys are out of scope.

## Impact / Blast radius

From `graphify explain` on `create_app`, `ApiClient`, `build_server`, `fetch_feedback`
and `record`.

Create:
- `neuroroute/api/auth.py`: middleware check and `client_headers()`
- `tests/test_auth.py`

Modify:
- `neuroroute/config.py`: `gateway_api_key`
- `neuroroute/api/main.py`: install the middleware
- `dashboard/data.py`, `neuroroute/mcp_server.py`, `scripts/demo_seed.py`,
  `scripts/retrain_router.py`: send the key
- `docker-compose.yml`: pass `GATEWAY_API_KEY` to the dashboard and MCP services
- `.env.example`, `README.md`, `tests/conftest.py`: document and isolate the setting
- `openspec/changes/archive/2026-12-03-add-cache-and-integrations/tasks.md`: name the
  benchmark run that replaced the one measured without retrieval
