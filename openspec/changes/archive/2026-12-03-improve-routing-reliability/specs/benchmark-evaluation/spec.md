## ADDED Requirements

### Requirement: Selected systems can be re-answered
`run_eval --refresh <systems>` SHALL ignore cached answers for the named systems while other systems replay from the response cache. New answers MUST still be written to the cache.

#### Scenario: Code change in NeuroRoute
- **WHEN** the run uses `--refresh neuroroute_cheap,neuroroute,neuroroute_best`
- **THEN** the three NeuroRoute systems answer every item again and the fixed baselines make no model calls for items already cached
