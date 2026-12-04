## MODIFIED Requirements

### Requirement: Test bench routes a query and shows its path
The web frontend SHALL let a user enter a query or pick a recorded demo query, turn the cache off, attach image, audio or PDF files and route it through the gateway. It MUST NOT ask the user to choose a routing mode or a model: every query is sent with the default policy and the gateway decides the path. It MUST show confidence, cost, latency, escalations and stop reason, the answer, the execution diagram with escalations distinguished from the answering attempt without relying on colour alone, per-node and per-attempt tables, and Correct/Wrong feedback.

#### Scenario: Escalated route
- **WHEN** a route escalates from tier 1 to tier 2
- **THEN** the diagram draws both attempts, a labelled escalation edge, and marks tier 2 as the answering attempt

#### Scenario: Gateway error
- **WHEN** the gateway is unreachable or answers with an error
- **THEN** an error slip names the problem and the form stays usable

#### Scenario: Wrong answer evicted
- **WHEN** the user marks a cached answer wrong
- **THEN** the bench says the cached answer was removed

#### Scenario: No mode choice
- **WHEN** the user opens the test bench
- **THEN** there is no mode or model selector and routed queries use the default policy
