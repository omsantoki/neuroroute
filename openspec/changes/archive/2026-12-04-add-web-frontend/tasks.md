## 1. Scaffold

- [x] 1.1 Create the Vite + React + TS app in `web/` with the `/api` proxy and `/data` dev middleware
- [x] 1.2 Write `DESIGN.md` and the design tokens (section hues, leaf solver, type, motion)

## 2. Logic

- [x] 2.1 Port route DAG + layout, savings estimate, comparison and Pareto front to `web/src/lib/`; verify with vitest

## 3. Sections

- [x] 3.1 Manual shell: board, leaf, tab rail, spine, errata slips
- [x] 3.2 Overview with a recorded route diagram and the benchmark comparison
- [x] 3.3 Test bench: route form, readings, answer, diagram, tables, feedback
- [x] 3.4 Characteristics: comparison, cost vs accuracy, latency, escalation, per-category accuracy
- [x] 3.5 Log: recent queries, node events, savings estimate, feedback labels
- [x] 3.6 Appendix: endpoints, modes, client usage

## 3b. Finish review

- [x] 3b.1 Expose mode thresholds on `/health` and draw the bar on the ladder; verify in `tests/test_health.py`
- [x] 3b.2 Apply the review's frontend fixes (footnotes from data, stepped climb, diagram scale, tab rail, leaf target, phone layout, bench copy, chart labels, self-hosted fonts)

## 4. Deploy and verify

- [x] 4.1 Dockerfile, nginx template and `web` compose service; README section
- [x] 4.2 `npm test`, `npm run build`, `uv run pytest -q`, ruff; route a cached demo query in the browser
- [x] 4.3 `graphify update .` and confirm the new modules
