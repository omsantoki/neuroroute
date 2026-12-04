## MODIFIED Requirements

### Requirement: Live routing view
The dashboard SHALL let a user enter a query and optionally attach image, audio or PDF files, send it to the API with the default routing policy, and show the answer, the execution graph that ran (with escalations visibly distinguished from the attempt that produced the answer) and a per-node table of kind, model, tokens, cost, latency and confidence. It MUST NOT ask the user to choose a routing mode or a model. API errors MUST be shown as a message, not a crash.

#### Scenario: Query with an escalation
- **WHEN** a routed query escalates from tier 1 to tier 2
- **THEN** the graph shows both attempts, an escalation edge between them, and the tier 2 nodes marked as the answering attempt

#### Scenario: API unreachable
- **WHEN** the API cannot be reached
- **THEN** the Live tab shows an error message with the configured API URL
