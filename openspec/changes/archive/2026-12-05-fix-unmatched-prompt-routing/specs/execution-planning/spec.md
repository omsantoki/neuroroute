## MODIFIED Requirements

### Requirement: Per-query compute budget
The planner SHALL allocate each query a cost and latency budget from its difficulty, scaled by the routing mode and raised for high-risk queries, raised to the configured minimum for the plan's start tier, and never above the configured global caps.

#### Scenario: Easy query gets a small budget
- **WHEN** a difficulty-1 query is planned in balanced mode and starts at tier 1
- **THEN** its budget is the difficulty-1 base cost and latency

#### Scenario: Caps bound the budget
- **WHEN** scaling would exceed `MAX_COST_PER_QUERY_USD` or `MAX_LATENCY_MS`
- **THEN** the budget equals the cap

#### Scenario: Learned tier 3 on an easy query
- **WHEN** the learned router suggests tier 3 for a difficulty-1 query in balanced mode and the tier 3 start minimum is $0.04 and 30 s
- **THEN** the plan starts at tier 3 with a budget of at least $0.04 and 30 s, capped by the global limits

### Requirement: Fast lane
Easy, low-risk queries of the configured task types in the configured modes SHALL take the fast lane: no learned-router call, and tier-1 samples and the tier-1 verifier run with the fast-lane reasoning effort. Unmatched queries MUST NOT take the fast lane.

#### Scenario: Greeting in balanced mode
- **WHEN** "Hi there!" is routed in balanced mode
- **THEN** the plan is marked fast lane, no router node runs and the tier-1 samples and verifier use minimal reasoning effort

#### Scenario: Unmatched instruction
- **WHEN** an unmatched difficulty-1 query is routed in balanced mode
- **THEN** the plan is not marked fast lane and the learned router runs

## ADDED Requirements

### Requirement: Unmatched query policy
The policy SHALL define, for unmatched queries, the system prompt key and a minimum cost and latency budget. Unmatched queries MUST use that prompt instead of the chat prompt, in NeuroRoute and in the fixed baselines, and their budget MUST be raised to that minimum, never above the global caps.

#### Scenario: Unmatched budget and prompt
- **WHEN** an unmatched difficulty-1 query is planned and the unmatched policy sets the default prompt and a minimum of $0.04 and 30 s
- **THEN** the samples use the default system prompt and the plan's budget is at least $0.04 and 30 s
