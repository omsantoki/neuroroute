# web-frontend Specification

## Purpose
TBD - created by archiving change add-web-frontend. Update Purpose after archive.

## Requirements

### Requirement: Overview explains the gateway with measured numbers
The web frontend SHALL open on an overview that states what NeuroRoute does, draws a recorded route from `scripts/demo_run.json` as a block diagram, and compares the NeuroRoute modes with `fixed_large` using only values read from the newest benchmark results file. The README's caveats MUST appear next to the numbers.

#### Scenario: Results available
- **WHEN** `benchmark/results/` holds results files
- **THEN** the overview's comparison uses the file with the newest timestamp

#### Scenario: No results
- **WHEN** no results file exists
- **THEN** the overview says how to run the benchmark instead of showing numbers

### Requirement: Test bench routes a query and shows its path
The web frontend SHALL let a user enter a query or pick a recorded demo query, turn the cache off, attach image, audio or PDF files and route it through the gateway. It MUST NOT ask the user to choose a routing mode or a model: every query is sent with the default policy and the gateway decides the path. It MUST show confidence, cost, latency, escalations and stop reason, the answer, the execution diagram with escalations distinguished from the answering attempt without relying on colour alone, per-node and per-attempt tables, and Correct/Wrong feedback.

#### Scenario: Escalated route
- **WHEN** a route escalates from tier 1 to tier 2
- **THEN** the diagram draws both attempts, a labelled escalation edge, and marks tier 2 as the answering attempt

#### Scenario: Gateway error
- **WHEN** the gateway is unreachable or answers with an error
- **THEN** an error slip names the problem and the form stays usable

#### Scenario: Wrong answer evicted
- **WHEN** the user marks a cached answer wrong
- **THEN** the bench says the cached answer was removed

#### Scenario: No mode choice
- **WHEN** the user opens the test bench
- **THEN** there is no mode or model selector and routed queries use the default policy

### Requirement: Characteristics show the benchmark comparison
The web frontend SHALL let the user pick a results file and a NeuroRoute mode and show the comparison with `fixed_large`, a cost vs accuracy chart with the Pareto front, p50 and p95 latency, escalation rate per system, accuracy per category, and a table of all systems.

#### Scenario: Mode switch
- **WHEN** the user picks `best`
- **THEN** the comparison shows the `neuroroute_best` deltas from the file

### Requirement: Log shows telemetry, savings estimate and labels
The web frontend SHALL list recent routed queries with their node events, the actual cost against an always-large estimate priced from `prices.yaml` at the tier 3 model's rates (labelled as an estimate), and the latest feedback labels.

#### Scenario: Tier 3 not priced
- **WHEN** the tier 3 model has no price entry
- **THEN** the estimate reads unavailable instead of zero

### Requirement: The browser never holds the gateway key
Requests from the frontend SHALL go to a same-origin `/api` proxy, and the proxy MUST add the gateway key when one is configured. The key MUST NOT appear in the built bundle.

#### Scenario: Key configured
- **WHEN** `GATEWAY_API_KEY` is set and the frontend routes a query
- **THEN** the gateway accepts the request and the bundle contains no key

### Requirement: Proxy forwards the client address
The web container's `/api/` proxy SHALL append the client address to `X-Forwarded-For`, so the gateway can rate limit browser users per client.

#### Scenario: Browser route
- **WHEN** a browser sends a route through the web frontend
- **THEN** the API sees the browser's address in `X-Forwarded-For`
