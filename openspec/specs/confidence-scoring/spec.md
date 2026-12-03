# confidence-scoring Specification

## Purpose
Produces a 0..1 confidence score for an attempt's answer without an expensive judge model, so the ladder can decide whether to stop or escalate.

## Requirements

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
Overall confidence SHALL be a weighted average of the available components (agreement, format, verifier score, retrieval score and hard checks) with weights taken from the policy file or its calibration overlay. With only one successful sample, a per-tier prior MUST replace the agreement score. A failed code or math check MUST cap the confidence at the configured cap; a failed grounding check only lowers it, because word overlap cannot prove an answer wrong. The result MUST be in 0..1.

#### Scenario: Single sample
- **WHEN** only one sample succeeded, its format is valid and no other component is available
- **THEN** confidence equals the weighted average of the tier prior and the format score

#### Scenario: Failed hard check
- **WHEN** the samples agree but the answer's code fails the asserts given in the query
- **THEN** confidence is at most the hard-check cap

### Requirement: Verifier score
When the policy enables the verifier for a tier, an LLM verifier SHALL rate the chosen answer for the query (and retrieved excerpts, if any) and return a score in 0..1 that is included in the combined confidence. A verifier failure MUST leave the confidence computed without it.

#### Scenario: Verifier rejects
- **WHEN** two cheap samples agree but the verifier scores the answer 0
- **THEN** the combined confidence is lower than it would be without the verifier

### Requirement: Hard checks
The scorer SHALL run the hard checks that apply: for code answers, run them against asserts found in the query in the sandbox; for math answers, re-evaluate the arithmetic equalities in the answer and compare the final number with the calculator result when there is one; for retrieval answers, check that the answer's key terms appear in the retrieved excerpts. Each check MUST report pass, fail or not applicable. The calculator result MUST be used only when the query is a direct calculation request, not a word problem that merely contains numbers.

#### Scenario: Word problem with a fraction
- **WHEN** a word problem mentions "1/6 of the 24 liters" and the answer's final number is 12
- **THEN** the math check does not compare the answer with 1/6

#### Scenario: Wrong arithmetic step
- **WHEN** an answer contains the line "9 × 2 = 16"
- **THEN** the math check fails

### Requirement: Calibration
A calibration command SHALL collect attempt-level components on the benchmark's train split, fit the combiner weights, choose per-mode thresholds that reach the mode's target precision, and write them to a calibration file that the policy loader applies on top of the policy file.

#### Scenario: Calibration overlay
- **WHEN** a calibration file exists
- **THEN** the loaded policy uses its weights and thresholds instead of the hand-set ones

### Requirement: Verifier runs only when decisive
When the routing threshold for the attempt is known, the LLM verifier SHALL first compute the attempt's confidence with a verifier score of 0 and of 1. If both values are on the same side of the threshold, the verifier MUST NOT call its model; the node returns the check's answer and confidence and records that the verifier was skipped. Without a known threshold the verifier MUST always run.

#### Scenario: Agreeing samples in cheap mode
- **WHEN** both samples agree, the format is fine and the cheap threshold is 0.2165
- **THEN** the verifier model is not called and the attempt stops with the check's confidence

#### Scenario: Decisive verifier
- **WHEN** both samples agree in balanced mode (threshold 0.8889)
- **THEN** the verifier runs, because a low score would send the query up a tier

#### Scenario: Calibration
- **WHEN** an attempt runs without a threshold in its run context
- **THEN** the verifier always runs

### Requirement: Code checks apply to Python only
The code hard check SHALL determine the answer's language from the code fence tag, a language named in the query, or syntax that cannot be Python. Only Python code MUST be run against the query's asserts or compile-checked; code in any other language MUST report the check as not applicable, so it neither passes nor caps the confidence.

#### Scenario: C++ answer
- **WHEN** the query says "give in c++" and the answer is a fenced `cpp` block with no Python asserts in the query
- **THEN** the code check is not applicable and the confidence is not capped at 0.20

#### Scenario: Python answer
- **WHEN** the answer is a fenced `python` block that fails to compile
- **THEN** the code check fails as before
