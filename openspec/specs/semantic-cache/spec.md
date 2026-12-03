# semantic-cache Specification

## Purpose
TBD - created by archiving change add-cache-and-integrations. Update Purpose after archive.

## Requirements

### Requirement: Cache is checked before routing
When the cache is enabled and a query has no attachments, the router SHALL look the query up in the cache for the requested mode before running the learned router or any model attempt. An exact repeat (same mode, same text after lowercasing and collapsing whitespace) MUST hit without any model or embedding call. Otherwise the query MUST be embedded and MAY hit the most similar stored query of the same mode whose cosine similarity is at least the configured threshold and whose numbers are identical and in the same order.

#### Scenario: Exact repeat
- **WHEN** "What is the capital of France?" was answered confidently in balanced mode and the same text is sent again in balanced mode
- **THEN** the stored answer is returned with `cache_hit` true, path `["cache"]` and total cost 0

#### Scenario: Paraphrase above the threshold
- **WHEN** a stored query and a new query of the same mode have similarity 0.97, the threshold is 0.95 and neither contains numbers
- **THEN** the stored answer is returned with `cache_hit` true

#### Scenario: Different numbers
- **WHEN** "What is 17% of 240?" is stored and "What is 18% of 240?" is sent with similarity 0.99
- **THEN** the cache misses and the query is routed

#### Scenario: Different mode
- **WHEN** a query was stored in cheap mode and is sent in best mode
- **THEN** the cache misses

### Requirement: Only confident, cacheable answers are stored
After a missed lookup, the router SHALL store the result only when its stop reason is `confident`, its answer is non-empty, the query had no attachments and its profile does not need the web search tool. Entries MUST expire after the configured TTL and each mode MUST keep at most the configured number of entries, dropping the oldest first.

#### Scenario: Escalated to the top without confidence
- **WHEN** a route ends with stop reason `max_tier`
- **THEN** nothing is stored

#### Scenario: Web search query
- **WHEN** the profile of a confident route needs `web_search`
- **THEN** nothing is stored

### Requirement: Cache hits are visible in telemetry
A cache lookup SHALL appear as a `cache` node in the route's path and telemetry. On a hit it MUST be the only node, with no model tokens, `cache_hit` true on the event and the route, the original query id in `cached_from`, and cost equal to the lookup embedding cost (zero for an exact hit). On a miss the lookup embedding MUST be reused by the learned router instead of embedding the query twice.

#### Scenario: Hit recorded
- **WHEN** a query is served from the cache
- **THEN** the telemetry store has one route with `cache_hit` true and one `cache` event with zero model tokens

### Requirement: Cache failures never fail a route
If Redis or the embedding call fails during lookup or storage, the router SHALL log it, treat the lookup as a miss and answer the query normally.

#### Scenario: Redis down
- **WHEN** the Redis connection is refused
- **THEN** the query is routed and answered as if the cache were empty

### Requirement: Demo run can be preloaded
`scripts/demo_seed.py record` SHALL route a fixed list of demo queries through the API and save the results to `scripts/demo_run.json`. `scripts/demo_seed.py load` SHALL write those results into the cache as exact entries without any model or embedding call.

#### Scenario: Demo offline
- **WHEN** the demo run has been loaded and a demo query is sent in the recorded mode while the model APIs are unreachable
- **THEN** the recorded answer is returned from the cache

### Requirement: Cache survives a stack restart
The Redis service SHALL store its data in a named volume with append-only persistence, so cached answers, including preloaded demo answers, are still served after the stack is stopped and started again. Entries MUST still expire after their TTL.

#### Scenario: Restart before a demo
- **WHEN** the demo run was loaded, the stack is stopped with `docker compose down` and started again
- **THEN** a demo query is served from the cache without loading the demo again
