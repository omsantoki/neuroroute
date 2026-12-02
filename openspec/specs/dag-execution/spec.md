# dag-execution Specification

## Purpose
Executes an execution graph with maximum safe parallelism and records what every node cost, so routing can be fast and fully accounted for.

## Requirements

### Requirement: Independent nodes run in parallel
The runner SHALL start each node as soon as all of its dependencies have finished, so nodes without a dependency path between them run concurrently. A node MUST receive the results of its dependencies.

#### Scenario: Two independent samples
- **WHEN** a graph has two independent nodes that each take 100 ms
- **THEN** both finish in well under 200 ms of total wall time

#### Scenario: Dependent node
- **WHEN** node B depends on node A
- **THEN** B starts only after A has finished and receives A's result

### Requirement: Node failures are contained
A failing node SHALL produce a result with an error instead of stopping the run. Nodes that depend on it MUST still run and see the failed result.

#### Scenario: One sample fails
- **WHEN** one of two sample nodes raises an error
- **THEN** the run completes, that node's result carries the error and the check node still runs

### Requirement: Runs respect a deadline
The runner SHALL accept an optional deadline. A node still running when the deadline passes MUST be cancelled and recorded with a deadline error.

#### Scenario: Slow node
- **WHEN** a node takes longer than the remaining deadline
- **THEN** its result has a deadline error and the run returns without waiting for it

### Requirement: Every node emits a telemetry event
The runner SHALL emit exactly one telemetry event per executed node, containing the query id, node id, node kind, model, tokens in and out, cost, latency, confidence and error.

#### Scenario: Three-node graph
- **WHEN** a graph with three nodes runs
- **THEN** three telemetry events are emitted, one per node id
