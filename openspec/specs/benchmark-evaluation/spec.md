# benchmark-evaluation Specification

## Purpose
Runs NeuroRoute and the baselines over the benchmark and turns the outcomes into comparable cost, latency and accuracy numbers.

## Requirements

### Requirement: Evaluation run
The eval runner SHALL run each selected system over each dataset item with a configurable concurrency limit, check every answer, and record per item the system, category, answer, correctness, cost, latency, escalations and any error. A failing item MUST be recorded as incorrect, not abort the run.

#### Scenario: Provider error on one item
- **WHEN** one item's model call fails
- **THEN** that item is recorded with the error and counted as incorrect, and the run continues

### Requirement: Response cache
The runner SHALL cache each system's response per item and configuration, and a cached run MUST reproduce the previous answers without model calls.

#### Scenario: Re-run from cache
- **WHEN** the same run is repeated in cached mode
- **THEN** no model call is made and the metrics are identical

### Requirement: Metrics and reports
For each system, overall and per category, the runner SHALL compute accuracy, average cost per query, p50 and p95 latency and the percentage of queries that escalated, save them with the per-item records to a timestamped JSON file, and write a Markdown summary. Skipped items MUST be excluded from these metrics and counted separately.

#### Scenario: Metric math
- **WHEN** a system has latencies 100, 200, 300 and 400 ms with two of four answers correct
- **THEN** accuracy is 0.5, p50 is 250 ms and p95 is 385 ms

### Requirement: Plots
The plotting module SHALL produce a cost vs accuracy scatter with the Pareto front marked and a p50/p95 latency bar chart from a results file.

#### Scenario: Plot from results
- **WHEN** plots are generated from a results file
- **THEN** HTML chart files are written next to it

### Requirement: Selected systems can be re-answered
`run_eval --refresh <systems>` SHALL ignore cached answers for the named systems while other systems replay from the response cache. New answers MUST still be written to the cache.

#### Scenario: Code change in NeuroRoute
- **WHEN** the run uses `--refresh neuroroute_cheap,neuroroute,neuroroute_best`
- **THEN** the three NeuroRoute systems answer every item again and the fixed baselines make no model calls for items already cached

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
