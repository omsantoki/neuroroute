# baseline-pipelines Specification

## Purpose
Defines the fixed pipelines that NeuroRoute is compared against, so improvements are measured against realistic always-small and always-large setups.

## Requirements

### Requirement: Fixed single-tier baselines
The benchmark SHALL provide FixedSmall, FixedMid and FixedLarge baselines that answer every query with one call to the tier 1, tier 2 and tier 3 model respectively, using the same system prompts as NeuroRoute, and report the answer, cost and latency.

#### Scenario: FixedLarge
- **WHEN** FixedLarge answers a query
- **THEN** exactly one tier 3 model call is made and its cost and latency are reported

### Requirement: Full fixed pipeline
The FixedLargeFull baseline SHALL, for every query, retrieve the top documentation chunks as context, answer with the tier 3 model, ask the verifier model to check the answer, and revise once with the tier 3 model when the verifier rejects it. Its cost MUST include every call.

#### Scenario: Verifier rejects
- **WHEN** the verifier rejects the first answer
- **THEN** a second tier 3 call produces the final answer and both calls are counted in the cost
