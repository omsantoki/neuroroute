# route-api Specification

## Purpose
Exposes the router over HTTP so clients, the benchmark and the dashboard can send a query and see exactly how it was answered.

## Requirements

### Requirement: Route endpoint
The API SHALL expose `POST /route` accepting a JSON body with a non-empty `query` and an optional `mode` of `cheap`, `balanced` (default) or `best`. It MUST return a route result containing the query id, the answer, the mode, the query profile, the ordered list of executed node ids, per-node model, tokens, cost, latency and confidence, the overall confidence, the number of escalations, total cost, total latency, per-attempt summaries with their execution graphs, and the stop reason.

#### Scenario: Successful route
- **WHEN** a client posts `{"query": "What is 2+2?"}`
- **THEN** the response is 200 with a non-empty answer, mode `balanced` and at least one node with its cost and latency

#### Scenario: Invalid input
- **WHEN** a client posts an empty query or an unknown mode
- **THEN** the response is 422

#### Scenario: No secrets in the result
- **WHEN** a client calls `POST /route`
- **THEN** the response body does not contain any API key value

### Requirement: Routing failures are reported clearly
If every attempt fails, the endpoint SHALL respond with HTTP 502 and an error message without provider credentials. If the tier models are not configured, it MUST respond with HTTP 503 naming the missing setting.

#### Scenario: Tier models missing
- **WHEN** `MODEL_TIER1` is not set and a client posts a query
- **THEN** the response is 503 and the message names `MODEL_TIER1`

### Requirement: Upload endpoint
The API SHALL expose `POST /route/upload` accepting a multipart form with `query`, optional `mode` and one or more files, and MUST return the same route result as `POST /route`, including the conversion nodes. Files larger than the configured limit MUST be rejected with HTTP 413.

#### Scenario: Image upload
- **WHEN** a client uploads a PNG with a question
- **THEN** the response is 200 and the path starts with a vision node

#### Scenario: File too large
- **WHEN** a client uploads a file above the limit
- **THEN** the response is 413

### Requirement: Recent telemetry endpoint
The API SHALL expose `GET /telemetry/recent?limit=N` (1 to 500, default 50) returning the active telemetry backend and the most recent routed queries with their events. It MUST NOT include any secret values.

#### Scenario: Recent queries returned
- **WHEN** a query was routed and `GET /telemetry/recent` is called
- **THEN** the response contains that query's id, totals and node events

#### Scenario: Limit out of range
- **WHEN** `limit=0` or `limit=1000` is requested
- **THEN** the API responds with status 422

### Requirement: Route requests can skip the cache
`POST /route` SHALL accept `use_cache` (default true); when false the cache is neither read nor written for that request. Route results MUST include `cache_hit` and, for a hit, `cached_from` with the original query id.

#### Scenario: Cache bypass
- **WHEN** a cached query is sent with `use_cache` false
- **THEN** it is routed through the models and `cache_hit` is false
