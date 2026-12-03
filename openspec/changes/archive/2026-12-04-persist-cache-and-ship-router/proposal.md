## Why

Redis in docker compose has no volume, so restarting the stack wipes the response
cache, including the preloaded demo answers. A fresh clone also has no learned router,
because `models/*.pkl` is gitignored, so it routes differently from the benchmarked
setup until someone trains one.

## What Changes

- Redis keeps its data in a named volume with append-only persistence, so cached
  answers survive `docker compose down` / `up` (they are lost only with `down -v`).
- The trained router `models/router.pkl` (20 KB) is committed; retraining candidates
  (`models/*.candidate.pkl`) stay ignored.

## Capabilities

### New Capabilities

### Modified Capabilities
- `semantic-cache`: cached answers survive a stack restart.
- `runtime-config`: a fresh clone includes the trained router.

## Impact

`docker-compose.yml`, `.gitignore`, `models/router.pkl`, README. No code change.
