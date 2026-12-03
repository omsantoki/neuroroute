# route-feedback Specification

## Purpose
TBD - created by archiving change add-cache-and-integrations. Update Purpose after archive.

## Requirements

### Requirement: Feedback endpoint
The API SHALL expose `POST /feedback` with `query_id`, `correct` and an optional `comment`, storing the label for a recorded query and returning 404 for an unknown query id. A label of `correct: false` MUST also evict the cache entry that would answer that query again. `GET /feedback?limit=` SHALL return the newest labels with the query text, mode, path and answering tier, keeping only the latest label per query.

#### Scenario: Wrong answer reported
- **WHEN** a client posts `{"query_id": "<id>", "correct": false}` for a query whose answer is cached
- **THEN** the label is stored and the next identical query is routed again instead of served from the cache

#### Scenario: Unknown query
- **WHEN** the query id was never recorded
- **THEN** the response is 404

### Requirement: Router retraining from feedback
`scripts/retrain_router.py` SHALL train the learned router from benchmark labels plus feedback labels (correct at tier k gives k; wrong at tier k below 3 gives k+1; wrong at tier 3 gives 1; labels without a tier are skipped). Feedback joins the train split only and overrides a benchmark label for the same query. The new model MUST replace the current one only when its held-out accuracy is at least the current model's, unless forced.

#### Scenario: New model is worse
- **WHEN** the retrained model's held-out accuracy is lower than the current model's
- **THEN** the current model file is left unchanged and the script says why
