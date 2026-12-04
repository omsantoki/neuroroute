## Why

The gateway is going on a public VM (AWS EC2) for judges. The web frontend adds the gateway key on
the server, so anyone with the link can spend the OpenAI account. A per-client rate limit
and a daily spending cap bound that cost while the demo stays open without a password.

## What Changes

- Per-client fixed-window rate limit on the routing endpoints (`/route`, `/route/upload`,
  `/v1/chat/completions`), 429 with `Retry-After` when exceeded.
- Daily spending cap (UTC day) summed from each route's `total_cost_usd`. Once reached,
  only answers already in the semantic cache are served; other routes get 429.
- Counters live in Redis (shared across workers, survive restarts) with an in-memory
  fallback when Redis is unreachable.
- Client IP taken from `X-Forwarded-For` with a configured number of trusted proxy hops.
- All limits are off by default; the production compose override turns them on.
- `docker-compose.prod.yml`: Caddy with automatic HTTPS in front of the web frontend,
  no other public ports, restart policies.
- nginx forwards the client address to the API.

## Capabilities

### New Capabilities
- `usage-limits`: per-client rate limit and daily spending cap on routing endpoints.

### Modified Capabilities
- `web-frontend`: the proxy forwards the client address.

## Impact

API middleware path for routing calls, settings, nginx template, a new compose override
and README deploy notes. No change to routing behaviour when the limits are off.
