## ADDED Requirements

### Requirement: Recent queries can be read back
Both telemetry backends SHALL return the most recent routed queries, newest first and limited to a requested count, each with its node events.

#### Scenario: Newest first with events
- **WHEN** three queries were recorded and the two most recent are requested
- **THEN** two query rows are returned, newest first, each with the events recorded for its query id
