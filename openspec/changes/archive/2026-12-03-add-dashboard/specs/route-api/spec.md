## ADDED Requirements

### Requirement: Recent telemetry endpoint
The API SHALL expose `GET /telemetry/recent?limit=N` (1 to 500, default 50) returning the active telemetry backend and the most recent routed queries with their events. It MUST NOT include any secret values.

#### Scenario: Recent queries returned
- **WHEN** a query was routed and `GET /telemetry/recent` is called
- **THEN** the response contains that query's id, totals and node events

#### Scenario: Limit out of range
- **WHEN** `limit=0` or `limit=1000` is requested
- **THEN** the API responds with status 422
