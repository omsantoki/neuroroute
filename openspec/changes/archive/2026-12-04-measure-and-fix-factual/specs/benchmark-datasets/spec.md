## ADDED Requirements

### Requirement: Large held-out dataset
A builder SHALL write a large dataset of GSM8K, TriviaQA and MBPP items that excludes every item of the mixed dataset, with all items in the test split.

#### Scenario: No overlap
- **WHEN** the large dataset is built
- **THEN** none of its ids appear in `mixed.jsonl`

### Requirement: Hard factual dataset
A builder SHALL write a SimpleQA sample graded by the LLM judge against the reference answer.

#### Scenario: Judge item
- **WHEN** a SimpleQA row is converted
- **THEN** the item uses the `judge` checker with the dataset answer as its reference
