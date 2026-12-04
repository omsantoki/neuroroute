# usage-limits Specification

## Purpose
TBD - created by archiving change add-public-deployment. Update Purpose after archive.

## Requirements

### Requirement: Per-client rate limit
When `RATE_LIMIT_PER_MINUTE` is above zero, the API SHALL count routing requests (`POST /route`, `POST /route/upload`, `POST /v1/chat/completions`) per client and per minute, and SHALL answer requests over the limit with 429 and a `Retry-After` header without calling any model. Other endpoints MUST NOT be limited.

#### Scenario: Burst from one client
- **WHEN** the limit is 2 and one client sends three routes in the same minute
- **THEN** the third gets 429 with `Retry-After` and the router is not called

#### Scenario: Two clients
- **WHEN** two clients each send up to the limit
- **THEN** neither is refused

### Requirement: Daily spending cap
When `DAILY_BUDGET_USD` is above zero, the API SHALL add every route's `total_cost_usd` to a per-UTC-day total. Once the total reaches the cap, a route SHALL be served only if the semantic cache holds an answer for it; otherwise the response MUST be 429 with a message that the cap resets at 00:00 UTC.

#### Scenario: Cap reached, cached query
- **WHEN** the cap is reached and the query is in the cache
- **THEN** the cached answer is returned

#### Scenario: Cap reached, new query
- **WHEN** the cap is reached and the query is not cached
- **THEN** the response is 429 and no model is called

### Requirement: Client address behind proxies
The client SHALL be the address `TRUSTED_PROXY_HOPS` positions from the right of the `X-Forwarded-For` entries followed by the peer address, falling back to the leftmost entry when the chain is shorter. With zero hops the peer address is used.

#### Scenario: Spoofed header
- **WHEN** hops is 2 and a client prepends a fake address to `X-Forwarded-For`
- **THEN** the counted address is still the one the first trusted proxy recorded

### Requirement: Counters survive restarts
Counters SHALL be kept in Redis. When Redis fails, the API SHALL log a warning and keep counting in memory instead of failing the request.

#### Scenario: Redis down
- **WHEN** Redis is unreachable and limits are on
- **THEN** routes still succeed and the limits apply within the process
