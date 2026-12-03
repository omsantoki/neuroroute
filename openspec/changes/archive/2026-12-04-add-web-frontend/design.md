## Context

The gateway exposes `/health`, `/route`, `/route/upload`, `/feedback` and
`/telemetry/recent` with no CORS headers. Benchmark results are files in
`benchmark/results/`, demo routes are in `scripts/demo_run.json` and prices in
`neuroroute/telemetry/prices.yaml`. The Streamlit dashboard already ports the route
graph, savings estimate and headline logic in Python (`dashboard/data.py`,
`dashboard/graph_view.py`).

## Goals / Non-Goals

**Goals:** a demo-grade frontend that explains the mechanism in one viewport;
every number read from the API or a results file; no secrets in the browser;
works in `npm run dev` and in docker compose.

**Non-Goals:** changing the API, user accounts, streaming tokens, editing policies,
replacing the Streamlit dashboard.

## Decisions

**Same-origin proxy instead of CORS.** The Vite dev server and nginx both forward
`/api/*` to the gateway. The proxy adds `Authorization: Bearer $GATEWAY_API_KEY` when
set, so the key never reaches the bundle. Alternative: CORS middleware in FastAPI.
Rejected: it changes the API and would make the browser hold the key.

**Static data under `/data`.** `/data/results/` lists result files (nginx autoindex
JSON; the dev server emits the same shape), `/data/demo_run.json` and
`/data/prices.yaml` are served read-only from the repo. Alternative: new API
endpoints. Rejected for the same reason as above.

**Logic ported, not reinvented.** `web/src/lib/` ports `build_route_dag` and its
layered layout, `answer_sample`/`savings`, `comparison` and `pareto_front` to
TypeScript, covered by vitest with the same cases as the Python tests.

**Thresholds on `/health`.** The ladder compares each attempt's confidence with the mode's
bar. The bar lives in the policy (calibrated values from `planner/calibration.yaml`), so
`/health` returns `thresholds: {cheap, balanced, best}` read from the loaded policy. It is
additive and needs no model call. If the policy cannot be loaded, the field is omitted.

**Visual world.** Reference-manual grammar recorded in `DESIGN.md`: section boards in
fixed hues, an acetate leaf whose alpha is solved at runtime so the reading surface
lands in a fixed luminance band on every board, a stepped tab rail, 90 ms two-step
transitions, vermilion errata slips for errors.

## Impact / Blast radius

Graph queries (`graphify query "dashboard api client route telemetry benchmark
results"`) show the dashboard reaches the gateway only through `ApiClient` HTTP calls
and the results files; nothing in `neuroroute/` depends on it.

Create:
- `web/package.json`, `web/package-lock.json`, `web/tsconfig.json`, `web/vite.config.ts`,
  `web/index.html`, `web/Dockerfile`, `web/nginx.conf.template`, `web/.dockerignore`
- `web/src/**` (app, sections, components, lib, styles) and `web/src/lib/*.test.ts`
- `PRODUCT.md`, `DESIGN.md`

Modify:
- `neuroroute/api/main.py`: `/health` also returns each mode's confidence threshold, so the
  ladder figure can show why an attempt escalated (found during the finish review)
- `tests/test_health.py`: cover the new `thresholds` field
- `docker-compose.yml`: add the `web` service
- `.dockerignore`: keep `web/node_modules` out of the Python image
- `.gitignore`: ignore `web/node_modules`, `web/dist`
- `README.md`: frontend section and demo steps

## Risks / Trade-offs

- Two frontends to maintain → the Streamlit app stays as is; the web app reuses the
  same API and files, so neither blocks the other.
- Long routes (p95 up to 30 s) → proxy read timeout 180 s; the bench shows elapsed time
  against the latency cap while it waits.
