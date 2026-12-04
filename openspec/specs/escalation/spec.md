# escalation Specification

## Purpose
Climbs from cheap to expensive models only when needed, so most queries are answered cheaply while hard ones still get a strong model, within hard cost and latency budgets.

## Requirements

### Requirement: Ladder stops when confident
The ladder SHALL run tier attempts from the planned starting tier upward and stop at the first attempt whose confidence is at least the mode's threshold. It MUST NOT go above the mode's highest tier.

#### Scenario: Confident at tier 1
- **WHEN** the tier 1 attempt reaches the threshold
- **THEN** no tier 2 or tier 3 node runs, escalations is 0 and the stop reason is `confident`

#### Scenario: Low confidence escalates
- **WHEN** the tier 1 attempt is below the threshold and tier 2 reaches it
- **THEN** the answer comes from tier 2 and escalations is 1

#### Scenario: Top tier reached
- **WHEN** every allowed tier is below the threshold
- **THEN** the answer comes from the highest tier run and the stop reason is `max_tier`

### Requirement: Per-query cost budget
The ladder SHALL keep total spend for a query within the configured per-query cost cap. Before each escalation it MUST estimate the next attempt's cost and skip the escalation if spend plus the estimate exceeds the cap. If the planned starting tier's estimate already exceeds the cap, the ladder MUST start at the highest lower tier that fits, and tier 1 MUST always be allowed.

#### Scenario: Escalation would exceed the cap
- **WHEN** tier 1 is not confident and the tier 2 estimate would push spend over the cap
- **THEN** tier 2 does not run, the tier 1 answer is returned and the stop reason is `budget_cost`

### Requirement: Per-query latency budget
The ladder SHALL keep the query within the configured latency cap. Each attempt MUST run with a deadline equal to the remaining time, and no escalation MUST start when too little time is left.

#### Scenario: Latency budget used up
- **WHEN** tier 1 is not confident and the remaining time is below the minimum needed for another attempt
- **THEN** no further tier runs and the stop reason is `budget_latency`

### Requirement: Previous attempt is passed on
When escalating, the ladder SHALL include the previous attempt's answer and its confidence in the next tier's prompt so the stronger model can check and correct it.

#### Scenario: Escalation context
- **WHEN** the ladder escalates from tier 1 to tier 2
- **THEN** the tier 2 prompt contains the tier 1 answer

### Requirement: Failed attempts fall back
If an attempt produces no usable answer, the ladder SHALL escalate when allowed, and if no attempt produced an answer it MUST return an error stop reason instead of an empty successful result.

#### Scenario: All samples fail at the top tier
- **WHEN** every sample of every attempt fails
- **THEN** the result has stop reason `error`

### Requirement: Latency cap keeps the best answer so far
When the latency cap cancels an attempt's output node, the ladder SHALL use the best answer the attempt already produced: the self-consistency check's answer and confidence if the cancelled node was the verifier, otherwise the first finished sample with confidence 0. The route MUST note which node supplied the answer, and it stops with `budget_latency` as before.

#### Scenario: Verifier cut off
- **WHEN** both samples and the check finished but the verifier was still running at the deadline
- **THEN** the route returns the check's answer with the check's confidence instead of no answer

#### Scenario: Nothing finished
- **WHEN** no sample finished before the deadline
- **THEN** the attempt has no answer, as before

### Requirement: Ladder enforces the plan's budget
The ladder SHALL stop escalating when the next attempt's estimated cost would exceed the plan's cost budget or less than the minimum attempt time remains in the plan's latency budget, and SHALL report the plan in the route result.

#### Scenario: Cost budget stops escalation
- **WHEN** tier 1 is not confident and the tier 2 estimate exceeds the remaining plan budget
- **THEN** the route stops with stop reason `budget_cost` and returns the tier 1 answer

#### Scenario: Plan reported
- **WHEN** a query is routed
- **THEN** the result's `plan` lists the start tier, threshold, budget, risk and fast lane

### Requirement: Task-specific escalation path
When the query's task policy lists tiers to skip, the ladder SHALL leave those tiers out of the escalation path, except the starting tier. When the task policy asks for a lookup on escalation and the web search tool is available and enabled and did not run in the first attempt, the escalated attempt MUST run a web search node before its samples.

#### Scenario: Unsure trivia goes to the flagship with a lookup
- **WHEN** a factual query is unsure at tier 1 and the factual policy skips tier 2 and looks up on escalation
- **THEN** the next attempt is tier 3, and it runs a `web_search` node whose results reach the samples
