## ADDED Requirements

### Requirement: Feedback labels are stored
The telemetry store SHALL store feedback labels (query id, correct, comment, time) for recorded queries, report whether the query id exists, and list the newest labels joined with the query's text, mode and path, keeping only the latest label per query. The Postgres store MUST create its feedback table on start without changing existing tables.

#### Scenario: Two labels for one query
- **WHEN** a query is labelled correct and later wrong
- **THEN** the listing shows only the wrong label
