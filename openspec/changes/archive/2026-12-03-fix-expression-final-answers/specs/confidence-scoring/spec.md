## MODIFIED Requirements

### Requirement: Self-consistency agreement
When an attempt has two or more successful samples, the scorer SHALL compute an agreement score in 0..1 from normalized answer match (case, punctuation and whitespace ignored, and one short answer contained in the other counts as a match) and embedding similarity. When both answers contain a final numeric answer, agreement MUST be decided by whether those numbers are equal. A final answer written as a power, product or quotient (for example `2^10`, `2**10`, `1.5 × 10^3` or `\boxed{2^{10}}`) MUST count as the value of that expression, and a final answer written as `expression = value` MUST count as the value after the last `=`.

#### Scenario: Same answer different wording
- **WHEN** the samples are "Paris" and "The capital of France is Paris."
- **THEN** agreement is 1

#### Scenario: Different final numbers
- **WHEN** the samples end with "Final answer: 42" and "Final answer: 41"
- **THEN** agreement is 0 even if the texts are otherwise similar

#### Scenario: Final answer written as a power
- **WHEN** one sample ends with "Final answer: 2^10" and another with "Final answer: 1024"
- **THEN** both final numbers are 1024 and agreement is 1

#### Scenario: Embeddings unavailable
- **WHEN** the embedding call fails
- **THEN** agreement falls back to a local lexical similarity and scoring still succeeds
