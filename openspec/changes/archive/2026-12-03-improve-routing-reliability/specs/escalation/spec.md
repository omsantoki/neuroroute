## ADDED Requirements

### Requirement: Latency cap keeps the best answer so far
When the latency cap cancels an attempt's output node, the ladder SHALL use the best answer the attempt already produced: the self-consistency check's answer and confidence if the cancelled node was the verifier, otherwise the first finished sample with confidence 0. The route MUST note which node supplied the answer, and it stops with `budget_latency` as before.

#### Scenario: Verifier cut off
- **WHEN** both samples and the check finished but the verifier was still running at the deadline
- **THEN** the route returns the check's answer with the check's confidence instead of no answer

#### Scenario: Nothing finished
- **WHEN** no sample finished before the deadline
- **THEN** the attempt has no answer, as before
