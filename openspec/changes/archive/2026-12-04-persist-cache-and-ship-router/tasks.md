## 1. Changes

- [x] 1.1 Redis volume with append-only persistence in `docker-compose.yml`
- [x] 1.2 Commit `models/router.pkl`; keep candidates ignored
- [x] 1.3 README notes

## 2. Verify and record

- [x] 2.1 `docker compose down` then `up`: a demo query is still a cache hit (loaded, `down`, `up`: served from cache at $0)
- [x] 2.2 `git check-ignore` shows `router.pkl` tracked and candidates ignored
- [x] 2.3 Run `uv run pytest -q`; all pass
