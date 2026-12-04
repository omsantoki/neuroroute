## ADDED Requirements

### Requirement: Task-specific escalation path
When the query's task policy lists tiers to skip, the ladder SHALL leave those tiers out of the escalation path, except the starting tier. When the task policy asks for a lookup on escalation and the web search tool is available and enabled and did not run in the first attempt, the escalated attempt MUST run a web search node before its samples.

#### Scenario: Unsure trivia goes to the flagship with a lookup
- **WHEN** a factual query is unsure at tier 1 and the factual policy skips tier 2 and looks up on escalation
- **THEN** the next attempt is tier 3, and it runs a `web_search` node whose results reach the samples
