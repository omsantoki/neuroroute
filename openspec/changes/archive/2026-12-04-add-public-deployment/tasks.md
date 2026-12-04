## 1. Limits

- [x] 1.1 Settings for rate limit, daily budget and trusted hops (off by default)
- [x] 1.2 `neuroroute/api/limits.py` with Redis and memory stores, client address, checks
- [x] 1.3 Check and record in `run_route`; cached answers allowed over the cap
- [x] 1.4 Tests for windows, cap, cache allowance, forwarded addresses, Redis fallback

## 2. Deployment

- [x] 2.1 nginx forwards the client address
- [x] 2.2 `docker-compose.prod.yml` with Caddy, closed ports, limits on, restart policies
- [x] 2.3 README deploy section and `.env.example`

## 3. Verify

- [x] 3.1 pytest, ruff, web build
- [x] 3.2 Deploy to the VM and check limits live
