## Why

The router produces rich per-query detail (attempts, per-node cost, latency and
confidence) and the benchmark writes full reports, but the only way to see
either is raw JSON or markdown. A demo and day-to-day tuning both need a view
that shows the path a query took, how NeuroRoute compares with the fixed
pipelines, and how much the live traffic saves against always using the
largest model.

## What Changes

- New Streamlit dashboard in `dashboard/`, run as a `dashboard` service in
  docker compose. It talks to the API over HTTP and never needs model keys.
  - Live tab: query box, mode selector, optional image/audio/PDF upload; shows
    the execution graph that ran (escalations highlighted), a per-node
    cost/latency/confidence table and the answer.
  - Benchmark tab: latest `benchmark/results/*.json`; headline cards
    (NeuroRoute vs fixed_large), cost vs accuracy Pareto chart, p50/p95 latency,
    % escalated and accuracy per category.
  - Telemetry tab: recent routed queries and the total cost saved against an
    always-large counterfactual.
- Telemetry store gains a read method for recent queries with their events;
  the API exposes it as `GET /telemetry/recent`.
- PDF attachments are converted to text locally (no model call) instead of
  being ignored, so the upload box accepts the three file kinds it advertises.

## Capabilities

### New Capabilities
- `dashboard`: live routing view, benchmark comparison and telemetry summary.

### Modified Capabilities
- `telemetry-store`: recent queries and their events can be read back.
- `route-api`: adds `GET /telemetry/recent`.
- `multimodal-input`: PDF attachments become text.

## Impact

- New: `dashboard/app.py`, `dashboard/data.py`, `dashboard/graph_view.py`,
  `neuroroute/executor/tools/pdf_text.py`, `.streamlit/config.toml`, tests.
- Modified: `neuroroute/telemetry/store.py`, `neuroroute/api/main.py`,
  `neuroroute/executor/multimodal.py`, `neuroroute/executor/tools/__init__.py`,
  `docker-compose.yml`, `Dockerfile`, `pyproject.toml`, `.env.example`, `README.md`.
- New dependency: `pypdf` (pure Python PDF text extraction).
