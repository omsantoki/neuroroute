## ADDED Requirements

### Requirement: Route requests can skip the cache
`POST /route` SHALL accept `use_cache` (default true); when false the cache is neither read nor written for that request. Route results MUST include `cache_hit` and, for a hit, `cached_from` with the original query id.

#### Scenario: Cache bypass
- **WHEN** a cached query is sent with `use_cache` false
- **THEN** it is routed through the models and `cache_hit` is false
