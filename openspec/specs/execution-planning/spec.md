# execution-planning Specification

## Purpose
Maps a query profile and routing mode to a concrete, inspectable execution plan, so routing decisions come from an editable policy table instead of code.

## Requirements

### Requirement: Policy table drives tier selection
The planner SHALL read a policy file that defines, per routing mode (cheap, balanced, best), a confidence threshold, a tier offset and a highest allowed tier, and an ordered list of rules that match on difficulty range and task type to a starting tier. The first matching rule MUST win. The resulting starting tier MUST be the rule tier plus the mode offset, clamped between 1 and the mode's highest tier.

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
