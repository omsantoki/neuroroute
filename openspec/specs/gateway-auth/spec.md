# gateway-auth Specification

## Purpose
TBD - created by archiving change add-gateway-auth. Update Purpose after archive.

## Requirements

### Requirement: Optional gateway API key
When `GATEWAY_API_KEY` is set, the API SHALL reject every request without that key with 401, except `/health`, `/docs`, `/redoc` and `/openapi.json`. The key MUST be accepted as `Authorization: Bearer <key>` or `X-API-Key: <key>` and compared in constant time. Under `/v1/` the 401 body MUST use OpenAI's error format with code `invalid_api_key`. When the setting is unset, every endpoint MUST stay open. The key MUST never appear in logs or responses.

#### Scenario: Missing key
- **WHEN** a key is configured and `POST /route` arrives without one
- **THEN** the response is 401 and no model is called

#### Scenario: OpenAI client with the gateway key
- **WHEN** an OpenAI SDK client uses the gateway key as its `api_key`
- **THEN** chat completions work as without a key

#### Scenario: Health check
- **WHEN** a key is configured and `GET /health` arrives without one
- **THEN** the response is 200

### Requirement: Clients send the key
The dashboard, the MCP server and the scripts that call the API SHALL send `GATEWAY_API_KEY` from their environment as a Bearer token when it is set, and send no auth header when it is unset.

#### Scenario: Dashboard behind a key
- **WHEN** the API and the dashboard share `GATEWAY_API_KEY`
- **THEN** the dashboard's routes, telemetry and feedback calls succeed
