## MODIFIED Requirements

### Requirement: Learned tier suggestion
When a trained router model is available, the analyzer SHALL predict the cheapest sufficient tier from the query embedding and heuristic features. If the prediction and the heuristic policy tier agree, that tier MUST be used; if they disagree, a cheap LLM call MUST choose between them. When the suggestion may only raise the heuristic tier (the policy's `start_from_difficulty`), a prediction at or below the heuristic tier MUST return the heuristic tier with source `heuristic` and no LLM call. Without a model file, the analyzer MUST behave as before. The profile MUST record which source decided.

#### Scenario: Agreement
- **WHEN** the classifier and the heuristic rules both suggest tier 1
- **THEN** no LLM call is made and the profile source is `learned`

#### Scenario: Disagreement
- **WHEN** the classifier suggests tier 1 and the heuristic rules suggest tier 3
- **THEN** an LLM call picks the tier and the profile source is `llm`

#### Scenario: Lower prediction under the difficulty floor
- **WHEN** suggestions may only raise the heuristic tier, the classifier suggests tier 1 and the heuristic rules suggest tier 3
- **THEN** no LLM call is made, the tier is 3 and the profile source is `heuristic`

#### Scenario: No model file
- **WHEN** no trained router file exists
- **THEN** the profile source is `heuristic` and routing uses the policy rules
