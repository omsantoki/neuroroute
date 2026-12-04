## ADDED Requirements

### Requirement: Per-query compute budget
The planner SHALL allocate each query a cost and latency budget from its difficulty, scaled by the routing mode and raised for high-risk queries, and never above the configured global caps.

#### Scenario: Easy query gets a small budget
- **WHEN** a difficulty-1 query is planned in balanced mode
- **THEN** its budget is the difficulty-1 base cost and latency

#### Scenario: Caps bound the budget
- **WHEN** scaling would exceed `MAX_COST_PER_QUERY_USD` or `MAX_LATENCY_MS`
- **THEN** the budget equals the cap

### Requirement: High-risk handling
For high-risk queries the planner SHALL start at the risk minimum tier (within the mode's maximum tier), use at least the risk minimum confidence threshold, and require an LLM verifier on every attempt.

#### Scenario: High-risk query in balanced mode
- **WHEN** a high-risk difficulty-1 query is planned in balanced mode
- **THEN** the plan starts at tier 2, its threshold is at least the risk minimum and verification is required

### Requirement: Fast lane
Easy, low-risk queries of the configured task types in the configured modes SHALL take the fast lane: no learned-router call, and tier-1 samples and the tier-1 verifier run with the fast-lane reasoning effort.

#### Scenario: Greeting in balanced mode
- **WHEN** "Hi there!" is routed in balanced mode
- **THEN** the plan is marked fast lane, no router node runs and the tier-1 samples and verifier use minimal reasoning effort
