## ADDED Requirements

### Requirement: Alias match ignores disambiguation suffixes
The exact checker SHALL also accept an alias with a trailing parenthetical removed.

#### Scenario: TriviaQA colour alias
- **WHEN** the expected aliases include "White (Colour)" and the answer is "White."
- **THEN** the answer is correct

### Requirement: Ablation and threshold variants
The evaluation SHALL run named NeuroRoute variants in the same run: ablations that disable the verifier, escalation, hard checks, context tools or the fast lane, and confidence-bar variants for given thresholds. Each variant MUST be reported as its own system.

#### Scenario: Verifier ablation
- **WHEN** the run is started with `--variants no_verifier`
- **THEN** the report has a `neuroroute-no_verifier` system whose policy has no verifier on any tier

### Requirement: Oracle, confidence and difficulty breakdowns
When the fixed tier baselines are present, the report SHALL include a perfect-router row (cheapest correct fixed tier per item), and for each NeuroRoute system the share of the always-large saving it captures, accuracy per confidence bucket, and accuracy, cost and latency per analyzer difficulty.

#### Scenario: Oracle row
- **WHEN** an item is answered correctly by tier 2 and tier 3 but not tier 1
- **THEN** the oracle counts it correct at the tier 2 cost

### Requirement: Risk-flag evaluation
A risk evaluation SHALL report the analyzer's precision and recall for high-risk requests over a labelled set that includes low-risk look-alikes, and optionally route the high-risk items and report their start tier, verification, final tier, cost and latency.

#### Scenario: Look-alike
- **WHEN** a labelled low-risk item about money arithmetic is flagged high risk
- **THEN** it counts as a false positive

### Requirement: Semantic cache evaluation
A cache evaluation SHALL store the first query of each labelled pair, look up the second, and report correct hits, missed paraphrases and wrong hits.

#### Scenario: Different numbers
- **WHEN** the pair differs only in a number
- **THEN** a hit counts as a wrong hit
