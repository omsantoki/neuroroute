## ADDED Requirements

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
