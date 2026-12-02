## MODIFIED Requirements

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
