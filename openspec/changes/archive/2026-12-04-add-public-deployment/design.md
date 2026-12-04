## Context

`run_route` in `neuroroute/api/main.py` is the single path behind `POST /route`,
`POST /route/upload` and the OpenAI-compatible endpoint. Redis already backs the
semantic cache. The browser reaches the API through the web container's nginx, and in
production through Caddy before that.

## Decisions

**Check inside `run_route`.** One place covers all three routing endpoints, and the
OpenAI router already turns `HTTPException` into its error format. Health, telemetry and
feedback stay unlimited (they do not call models).

**Fixed one-minute window per client.** `INCR` on `nr:limit:rate:<ip>:<minute>` with a
70 s expiry. Simple, one round trip, good enough for a demo.

**Spend counter per UTC day.** `INCRBYFLOAT nr:limit:spend:<date>` after every route
(including failed ones, which still paid for attempts), expiring after two days. Over
the cap, the cache is looked up first; a hit is routed as usual (it costs nothing), a
miss is refused with 429 and a message saying when the cap resets.

**Trusted hops.** The client is the address `TRUSTED_PROXY_HOPS` steps from the right of
`X-Forwarded-For` plus the peer address. Caddy drops forwarded headers from untrusted
clients and nginx appends, so in production (Caddy → nginx → API) hops = 2 and a spoofed
header cannot pick another client's bucket.

**Fail open to memory.** A Redis error logs a warning and uses an in-process counter, so
the demo keeps working and the limits still hold within that process.

## Impact / Blast radius

Graph query (`graphify query "API route endpoints auth gateway key redis cache client"`)
and reads of `run_route`, `create_app`, `key_middleware`, `SemanticCache.lookup` give:

Create:
- `neuroroute/api/limits.py`: stores, client address, `UsageLimits`
- `tests/test_limits.py`
- `docker-compose.prod.yml`

Modify:
- `neuroroute/api/main.py`: build limits, check and record in `run_route`
- `neuroroute/config.py`: `rate_limit_per_minute`, `daily_budget_usd`, `trusted_proxy_hops`
- `tests/conftest.py`: clear the new env vars
- `web/nginx.conf.template`: forward the client address
- `.env.example`, `README.md`

## Risks / Trade-offs

- In-memory fallback is per process; with one uvicorn worker that is the whole API.
- The spend counter is updated after a route finishes, so concurrent routes can pass the
  cap by a few cents.
