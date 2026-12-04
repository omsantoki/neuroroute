## ADDED Requirements

### Requirement: Per-task escalation policy
The policy SHALL allow, per task type, a list of tiers that escalation skips, a flag to run a web lookup before an escalated attempt, and a minimum per-query cost and latency budget. The minimum MUST raise the allocated budget but never above the global caps.

#### Scenario: Factual minimum budget
- **WHEN** a difficulty-1 factual query is planned and the factual task policy sets a minimum of $0.04 and 30 s
- **THEN** the plan's budget is at least $0.04 and 30 s, capped by `MAX_COST_PER_QUERY_USD` and `MAX_LATENCY_MS`
