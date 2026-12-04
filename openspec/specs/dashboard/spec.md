# dashboard Specification

## Purpose
TBD - created by archiving change add-dashboard. Update Purpose after archive.

## Requirements

### Requirement: Live routing view
The dashboard SHALL let a user enter a query and optionally attach image, audio or PDF files, send it to the API with the default routing policy, and show the answer, the execution graph that ran (with escalations visibly distinguished from the attempt that produced the answer) and a per-node table of kind, model, tokens, cost, latency and confidence. It MUST NOT ask the user to choose a routing mode or a model. API errors MUST be shown as a message, not a crash.

#### Scenario: Query with an escalation
- **WHEN** a routed query escalates from tier 1 to tier 2
- **THEN** the graph shows both attempts, an escalation edge between them, and the tier 2 nodes marked as the answering attempt

#### Scenario: API unreachable
- **WHEN** the API cannot be reached
- **THEN** the Live tab shows an error message with the configured API URL

### Requirement: Benchmark comparison view
The dashboard SHALL load the most recent benchmark results file and show headline cards comparing a selected NeuroRoute mode against `fixed_large` (cost saving, accuracy change, p50 latency change, share escalated), a cost vs accuracy chart with the Pareto front, p50/p95 latency bars, the escalation rate per system and accuracy per category. Values MUST come only from the results file.

#### Scenario: No results yet
- **WHEN** `benchmark/results/` contains no results file
- **THEN** the tab explains how to run the benchmark instead of failing

#### Scenario: Latest file is chosen
- **WHEN** several results files exist
- **THEN** the one with the newest timestamp in its name is shown by default

### Requirement: Telemetry view with savings estimate
The dashboard SHALL list recent routed queries from the API's telemetry endpoint and show total actual cost, the estimated cost of an always-large pipeline for the same queries, and the difference. The estimate MUST price the first answering sample's tokens at the tier 3 model's rates and MUST be labelled as an estimate.

#### Scenario: Savings computed
- **WHEN** two queries were answered at tier 1 for $0.0002 in total and their tier 3 estimate is $0.004
- **THEN** the tab shows $0.0038 saved (95%)

#### Scenario: Tier 3 model not priced
- **WHEN** the tier 3 model has no entry in the price table
- **THEN** the savings card says the estimate is unavailable instead of showing zero

### Requirement: Cache and feedback in the live view
The live view SHALL offer a "Use cache" option, show when an answer was served from the cache together with the original query id, and offer "Correct" and "Wrong" buttons that send feedback for the shown query. The telemetry table SHALL show whether each query was a cache hit.

#### Scenario: Marking an answer wrong
- **WHEN** the user clicks "Wrong" under a routed answer
- **THEN** feedback with `correct` false is posted for that query id and a confirmation is shown
