# confidence-scoring Specification

## Purpose
Produces a 0..1 confidence score for an attempt's answer without an expensive judge model, so the ladder can decide whether to stop or escalate.

## Requirements

### Requirement: Self-consistency agreement
When an attempt has two or more successful samples, the scorer SHALL compute an agreement score in 0..1 from normalized answer match (case, punctuation and whitespace ignored, and one short answer contained in the other counts as a match) and embedding similarity. When both answers contain a final numeric answer, agreement MUST be decided by whether those numbers are equal.

#### Scenario: Same answer different wording
- **WHEN** the samples are "Paris" and "The capital of France is Paris."
- **THEN** agreement is 1

#### Scenario: Different final numbers
- **WHEN** the samples end with "Final answer: 42" and "Final answer: 41"
- **THEN** agreement is 0 even if the texts are otherwise similar

#### Scenario: Embeddings unavailable
- **WHEN** the embedding call fails
- **THEN** agreement falls back to a local lexical similarity and scoring still succeeds

### Requirement: Format check
The scorer SHALL check the chosen answer for being non-empty, not truncated, not a refusal, containing code for code tasks and containing a number for math tasks, and produce a format score in 0..1.

#### Scenario: Empty answer
- **WHEN** the answer is empty
- **THEN** the format score is 0 and the overall confidence is 0

#### Scenario: Refusal
- **WHEN** the answer is a refusal such as "I'm sorry, but I can't help with that."
- **THEN** the format score is 0 and the overall confidence is 0

#### Scenario: Code task without code
- **WHEN** the task type is code and the answer contains no code
- **THEN** the format score is below 1

### Requirement: Combined confidence
Overall confidence SHALL be a weighted combination of agreement and format score with weights taken from the policy file. With only one successful sample, a per-tier prior MUST replace the agreement score. The result MUST be in 0..1.

#### Scenario: Single sample
- **WHEN** only one sample succeeded and its format is valid
- **THEN** confidence equals the agreement weight times the tier prior plus the format weight
