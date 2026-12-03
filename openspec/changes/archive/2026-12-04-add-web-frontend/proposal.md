## Why

The Streamlit dashboard shows everything the gateway does, but it reads as a
generic admin page. In a demo, judges have a few minutes to understand what
NeuroRoute decides per query and whether it beats a fixed pipeline. A purpose-built
web frontend can tell that story in one viewport, show each route as a diagram with
its readings, and keep the measured caveats next to the claims.

## What Changes

- New Vite + React + TypeScript app in `web/`, styled as a software reference
  manual: one coloured section board per division, the content on a milk acetate
  leaf, a stepped tab rail for navigation.
  - **Overview**: what the gateway does, a recorded route drawn as a block diagram,
    the benchmark comparison table and the routing procedure, from real files.
  - **Test bench**: route a query (mode, cache, attachments, recorded demo queries),
    then the readings, answer, execution diagram, node and attempt tables and
    Correct/Wrong feedback.
  - **Characteristics**: benchmark results file and mode pickers, comparison against
    `fixed_large`, cost vs accuracy with the Pareto front, latency, escalation rate and
    accuracy per category.
  - **Log**: recent routed queries with node events, the always-large savings estimate
    and the feedback labels.
  - **Appendix**: endpoints, modes and OpenAI/MCP usage.
- The browser never sees the gateway key: the dev server and nginx proxy `/api` to the
  gateway and add `Authorization` when `GATEWAY_API_KEY` is set.
- Benchmark results, demo runs and the price table are served read-only under `/data`.
- New `web` compose service (nginx) on `WEB_PORT` (default 8080). The Streamlit
  dashboard stays.

## Capabilities

### New Capabilities
- `web-frontend`: overview, routing test bench, benchmark characteristics, telemetry
  log and API appendix as a browser app.

### Modified Capabilities
- `service-health`: `/health` also lists each mode's confidence threshold.

## Impact

- New: `web/` (app, tests, Dockerfile, nginx template), `PRODUCT.md`, `DESIGN.md`.
- Modified: `neuroroute/api/main.py` (`/health` thresholds), `tests/test_health.py`,
  `docker-compose.yml`, `.dockerignore`, `.gitignore`, `README.md`.
- New toolchain: Node 20+ for the frontend build (already required for OpenSpec).
