## ADDED Requirements

### Requirement: Unmatched prompt dataset
The benchmark SHALL include a hand-written test set of prompts with no task keyword whose answers can be checked (numeric, or judged against a short reference). Every item MUST be analyzed as unmatched at difficulty 1.

#### Scenario: Analyzer agreement
- **WHEN** the unmatched dataset is analyzed
- **THEN** every item's profile is unmatched with difficulty 1
