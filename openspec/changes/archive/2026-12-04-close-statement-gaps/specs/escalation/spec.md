## ADDED Requirements

### Requirement: Ladder enforces the plan's budget
The ladder SHALL stop escalating when the next attempt's estimated cost would exceed the plan's cost budget or less than the minimum attempt time remains in the plan's latency budget, and SHALL report the plan in the route result.

#### Scenario: Cost budget stops escalation
- **WHEN** tier 1 is not confident and the tier 2 estimate exceeds the remaining plan budget
- **THEN** the route stops with stop reason `budget_cost` and returns the tier 1 answer

#### Scenario: Plan reported
- **WHEN** a query is routed
- **THEN** the result's `plan` lists the start tier, threshold, budget, risk and fast lane
