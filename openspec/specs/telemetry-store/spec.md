# telemetry-store Specification

## Purpose
Keeps a durable record of every node execution and every routed query, so cost, latency and escalation behaviour can be analysed and shown on the dashboard.

## Requirements

### Requirement: Events and query summaries are persisted
The telemetry store SHALL persist every node telemetry event and one summary row per routed query (query id, mode, answer, confidence, escalations, total cost, total latency, stop reason, time). It MUST create its tables on startup if they do not exist.

#### Scenario: Fresh database
- **WHEN** the store starts against an empty database
- **THEN** the event and query tables exist afterwards

#### Scenario: Route recorded
- **WHEN** a query is routed through three nodes
- **THEN** three event rows and one query row are stored with the same query id

### Requirement: Telemetry never breaks routing
A failure to write telemetry SHALL be logged and MUST NOT fail the route request. When the database is unreachable at startup, the service MUST keep running with an in-memory store and report which backend is active.

#### Scenario: Database down at startup
- **WHEN** the API starts and the database cannot be reached
- **THEN** the API starts, routes queries and reports the telemetry backend as `memory`

### Requirement: Recent queries can be read back
Both telemetry backends SHALL return the most recent routed queries, newest first and limited to a requested count, each with its node events.

#### Scenario: Newest first with events
- **WHEN** three queries were recorded and the two most recent are requested
- **THEN** two query rows are returned, newest first, each with the events recorded for its query id

### Requirement: Feedback labels are stored
The telemetry store SHALL store feedback labels (query id, correct, comment, time) for recorded queries, report whether the query id exists, and list the newest labels joined with the query's text, mode and path, keeping only the latest label per query. The Postgres store MUST create its feedback table on start without changing existing tables.

#### Scenario: Two labels for one query
- **WHEN** a query is labelled correct and later wrong
- **THEN** the listing shows only the wrong label
