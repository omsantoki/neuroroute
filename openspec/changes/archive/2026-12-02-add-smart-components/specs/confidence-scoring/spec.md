## MODIFIED Requirements

### Requirement: Combined confidence
Overall confidence SHALL be a weighted average of the available components (agreement, format, verifier score, retrieval score and hard checks) with weights taken from the policy file or its calibration overlay. With only one successful sample, a per-tier prior MUST replace the agreement score. A failed code or math check MUST cap the confidence at the configured cap; a failed grounding check only lowers it, because word overlap cannot prove an answer wrong. The result MUST be in 0..1.

#### Scenario: Single sample
- **WHEN** only one sample succeeded, its format is valid and no other component is available
- **THEN** confidence equals the weighted average of the tier prior and the format score

#### Scenario: Failed hard check
- **WHEN** the samples agree but the answer's code fails the asserts given in the query
- **THEN** confidence is at most the hard-check cap

## ADDED Requirements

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
