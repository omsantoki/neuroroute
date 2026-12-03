## Context

`docker-compose.yml` runs `redis:7-alpine` with no volume. The API mounts
`./models` read-only and loads `models/router.pkl` with `LearnedRouter.load`
(`pickle`, our own artifact). `scripts/retrain_router.py` writes
`models/router.candidate.pkl` and replaces `router.pkl` only when the new model is at
least as accurate.

## Goals / Non-Goals

**Goals:** the cache and demo answers survive restarts; a fresh clone routes like the
benchmarked setup.

**Non-Goals:** persisting cache entries beyond their TTL; versioning several models.

## Decisions

**Redis persistence.** A `redis_data` volume at `/data` and `--appendonly yes`, so
writes are logged as they happen rather than only at periodic snapshots. Cache entries
keep their own TTLs, so the volume cannot grow without bound beyond
`CACHE_MAX_ENTRIES` per mode.

**Commit the router model.** `.gitignore` keeps `models/*.pkl` and adds
`!models/router.pkl`. It is a pickle, which runs code when loaded. That is safe here
because the file is produced by our own training code and reviewed like any other
change. A retrain that replaces it shows up as a normal diff.

## Risks / Trade-offs

- A committed binary changes with every accepted retrain. → It is 20 KB, and
  retraining is rare and deliberate.
- Data persisted in Redis survives restarts, so a wrong cached answer outlives a
  restart too. → `correct: false` feedback already evicts it.

## Impact / Blast radius

From `graphify explain "LearnedRouter"`: loaded by `neuroroute/api/main.py`, written by
`train` and `scripts/retrain_router.py`; none of that code changes.

Modify:
- `docker-compose.yml`: Redis volume and append-only mode
- `.gitignore`: allow `models/router.pkl`
- `README.md`: restart and router notes

Create:
- `models/router.pkl` (committed, existing trained model)
