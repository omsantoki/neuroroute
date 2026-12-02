## ADDED Requirements

### Requirement: Learned tier suggestion
When a trained router model is available, the analyzer SHALL predict the cheapest sufficient tier from the query embedding and heuristic features. If the prediction and the heuristic policy tier agree, that tier MUST be used; if they disagree, a cheap LLM call MUST choose between them. Without a model file, the analyzer MUST behave as before. The profile MUST record which source decided.

#### Scenario: Agreement
- **WHEN** the classifier and the heuristic rules both suggest tier 1
- **THEN** no LLM call is made and the profile source is `learned`

#### Scenario: Disagreement
- **WHEN** the classifier suggests tier 1 and the heuristic rules suggest tier 3
- **THEN** an LLM call picks the tier and the profile source is `llm`

#### Scenario: No model file
- **WHEN** no trained router file exists
- **THEN** the profile source is `heuristic` and routing uses the policy rules

### Requirement: Router training
A training command SHALL label each train-split benchmark item with the cheapest tier whose fixed baseline answered correctly, train a logistic regression on query embeddings plus heuristic features, and save the model with its feature description and training metadata.

#### Scenario: Train
- **WHEN** the training command runs on a results file
- **THEN** a model file is written and the held-out accuracy is reported
