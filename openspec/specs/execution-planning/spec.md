# execution-planning Specification

## Purpose
Maps a query profile and routing mode to a concrete, inspectable execution plan, so routing decisions come from an editable policy table instead of code.

## Requirements

### Requirement: Policy table drives tier selection
The planner SHALL read a policy file that defines, per routing mode (cheap, balanced, best), a confidence threshold, a tier offset and a highest allowed tier, and an ordered list of rules that match on difficulty range and task type to a starting tier. The first matching rule MUST win. When the profile carries a learned tier suggestion, it MUST replace the rule tier, unless the policy's `start_from_difficulty` is on; then the rule tier is the lowest base tier and the suggestion can only raise it. The resulting starting tier MUST be the base tier plus the mode offset, clamped between 1 and the mode's highest tier.

#### Scenario: Easy query in balanced mode
- **WHEN** a profile with difficulty 1 is planned in balanced mode
- **THEN** the plan starts at tier 1

#### Scenario: Best mode shifts up
- **WHEN** a profile with difficulty 1 is planned in best mode
- **THEN** the plan starts at tier 2

#### Scenario: Cheap mode caps the tier
- **WHEN** a profile with difficulty 5 is planned in cheap mode
- **THEN** the plan never goes above the cheap mode's highest tier

#### Scenario: Invalid policy file
- **WHEN** the policy file references a tier that is not defined
- **THEN** loading the policy fails with a validation error

#### Scenario: Difficulty floor
- **WHEN** `start_from_difficulty` is on and a difficulty-4 math profile with a learned suggestion of tier 1 is planned in balanced mode
- **THEN** the plan starts at the rule tier 3

#### Scenario: Learned suggestion raises the start
- **WHEN** `start_from_difficulty` is on and a difficulty-1 profile with a learned suggestion of tier 2 is planned in balanced mode
- **THEN** the plan starts at tier 2

### Requirement: Each tier attempt is an execution graph
For each tier attempt the planner SHALL produce an execution graph as a JSON-serializable DAG. The graph MUST contain the configured number of independent model sample nodes for that tier, all using the model configured for that tier, and one confidence check node that depends on every sample. Context nodes (retrieval, calculator, web search) that the profile needs MUST run before the samples in the first attempt, and the samples MUST depend on them; later attempts reuse their results. When the policy enables the verifier for the tier, a verifier node MUST depend on the check node and be the output node; otherwise the check node is the output node. Model ids MUST come from settings, never from the policy file.

#### Scenario: Tier 1 attempt
- **WHEN** a tier 1 attempt is built for a chat query and tier 1 is configured with 2 samples and no verifier
- **THEN** the graph has two model nodes with no dependencies and a check node depending on both

#### Scenario: Documentation query
- **WHEN** the first attempt is built for a query that needs retrieval
- **THEN** a retrieval node exists and every sample node depends on it

#### Scenario: Verifier enabled
- **WHEN** the verifier is enabled for tier 1
- **THEN** the output node is a verifier node that depends on the check node

#### Scenario: Graph round-trip
- **WHEN** a built graph is serialized to JSON and parsed back
- **THEN** the parsed graph is equal to the original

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

### Requirement: High-risk handling
For high-risk queries the planner SHALL start at the risk minimum tier (within the mode's maximum tier), use at least the risk minimum confidence threshold, and require an LLM verifier on every attempt.

#### Scenario: High-risk query in balanced mode
- **WHEN** a high-risk difficulty-1 query is planned in balanced mode
- **THEN** the plan starts at tier 2, its threshold is at least the risk minimum and verification is required

### Requirement: Fast lane
Easy, low-risk queries of the configured task types in the configured modes SHALL take the fast lane: no learned-router call, and tier-1 samples and the tier-1 verifier run with the fast-lane reasoning effort. Unmatched queries MUST NOT take the fast lane.

#### Scenario: Greeting in balanced mode
- **WHEN** "Hi there!" is routed in balanced mode
- **THEN** the plan is marked fast lane, no router node runs and the tier-1 samples and verifier use minimal reasoning effort

#### Scenario: Unmatched instruction
- **WHEN** an unmatched difficulty-1 query is routed in balanced mode
- **THEN** the plan is not marked fast lane and the learned router runs

### Requirement: Per-task escalation policy
The policy SHALL allow, per task type, a list of tiers that escalation skips, a flag to run a web lookup before an escalated attempt, and a minimum per-query cost and latency budget. The minimum MUST raise the allocated budget but never above the global caps.

#### Scenario: Factual minimum budget
- **WHEN** a difficulty-1 factual query is planned and the factual task policy sets a minimum of $0.04 and 30 s
- **THEN** the plan's budget is at least $0.04 and 30 s, capped by `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS`

### Requirement: Unmatched query policy
The policy SHALL define, for unmatched queries, the system prompt key and a minimum cost and latency budget. Unmatched queries MUST use that prompt instead of the chat prompt, in NeuroRoute and in the fixed baselines, and their budget MUST be raised to that minimum, never above the global caps.

#### Scenario: Unmatched budget and prompt
- **WHEN** an unmatched difficulty-1 query is planned and the unmatched policy sets the default prompt and a minimum of $0.04 and 30 s
- **THEN** the samples use the default system prompt and the plan's budget is at least $0.04 and 30 s
