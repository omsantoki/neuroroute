## Context

`POST /route` and `POST /route/upload` return a `RouteResult` with `attempts`
(each carrying its `ExecutionGraph`), `nodes` (one `NodeResult` per executed
node, conversion nodes first) and totals. The telemetry store writes
`route_queries` and `telemetry_events` to Postgres (memory fallback) but has no
read path. `benchmark/run_eval.py` writes `benchmark/results/<stamp>.json` with
`meta`, `metrics`, `metrics_by_split`, `headline` and `records`;
`benchmark/plots.py` already builds the cost/accuracy and latency figures.

## Goals / Non-Goals

**Goals:** one dashboard covering live routing, benchmark comparison and
telemetry; reuse existing figure builders; no secrets in the dashboard process.

**Non-Goals:** authentication, editing policies from the UI, streaming
answers, OCR for scanned PDFs.

## Decisions

**Dashboard talks to the API, not to Postgres.** The Live and Telemetry tabs
call the API (`NEUROROUTE_API_URL`, default `http://localhost:8000`). The
benchmark tab reads result files from disk. Alternative: a second database
connection from Streamlit. Rejected: it duplicates the store logic, needs
database credentials in the dashboard and fails when the API is on the
in-memory store.

**Execution graph view.** Built from `RouteResult`: conversion nodes (from
`path` before the first attempt), then each attempt's graph with its own
`depends_on` edges. Escalation edges join attempt *n*'s output node to the
sample nodes of attempt *n+1*. Context nodes run only in the first attempt and
are drawn once. Layout is layered by topological depth (x) and spread within a
layer (y), drawn with plotly. Color carries one job, the node's role: the
attempt that produced the answer (categorical slot 1), escalated-from attempts
(slot 2, orange, plus dashed escalation edges) and context/conversion nodes
(neutral gray). Every node is direct-labeled with its id and kind, so identity
is never color alone; a legend names the three roles.

**Always-large counterfactual.** For each recorded query, the cost of one
tier 3 call with the same prompt and answer size: the first sample node of the
first attempt (`t<k>_s1`, falling back to the first LLM event) supplies
`tokens_in` and `tokens_out`, priced with the tier 3 model from `/health` and
`telemetry/prices.yaml`. Conversion, retrieval and embedding costs are the same
in both worlds and excluded from both sides of the saving. It is labelled an
estimate in the UI. The measured benchmark comparison sits on the benchmark tab.

**Theme.** Charts from `benchmark/plots.py` render on white, so the dashboard
pins Streamlit's light theme in `.streamlit/config.toml` and passes `theme=None`
to keep the figure styling.

**PDF text.** `pypdf` extracts text page by page, clipped to 20k characters.
PDFs run as a `tool` node (`pdf_text`) in the conversion graph, so they show in
the path and telemetry with zero cost. Pages with no text layer yield a note.

## Risks / Trade-offs

- Counterfactual uses tier 1 output length; a flagship model may write longer
  answers. → Shown as an estimate; the benchmark tab gives measured numbers.
- Long-running routes (p95 up to 30 s) → the dashboard HTTP timeout is set
  above `MAX_LATENCY_MS`.

## Impact / Blast radius

From `graphify query "api route endpoint RouteResult"`, `graphify explain
RouteResult|main.py|store.py|run_eval.py|metrics.py|plots.py|AttachmentConverter`.

Create:
- `dashboard/app.py` - Streamlit entry point with the three tabs
- `dashboard/data.py` - API client, results loading, table shaping, counterfactual
- `dashboard/graph_view.py` - DAG building and plotly figure
- `dashboard/charts.py` - escalation-rate bars and per-category accuracy heatmap (the
  benchmark charts that `benchmark/plots.py` does not already provide)
- `neuroroute/executor/tools/pdf_text.py` - PDF text extraction
- `.streamlit/config.toml` - light theme, headless server
- `tests/test_dashboard_data.py`, `tests/test_graph_view.py`
- `tests/fakes.py` - `make_pdf()` fixture builder shared by the PDF tests

Modify:
- `neuroroute/telemetry/store.py` - `recent()` on both stores and the protocol
- `neuroroute/api/main.py` - `GET /telemetry/recent`
- `neuroroute/executor/multimodal.py` - PDF attachments get a `pdf_text` node
- `neuroroute/executor/tools/__init__.py` - `pdf_text` tool in `ToolHandler`
- `neuroroute/escalation/ladder.py` - the learned router node never emitted a telemetry
  event (found while checking the Telemetry tab: path had `router`, events did not)
- `docker-compose.yml` - `dashboard` service
- `Dockerfile` - copy `.streamlit/`
- `pyproject.toml`, `uv.lock` - `pypdf`
- `.env.example` - `NEUROROUTE_API_URL`, `DASHBOARD_PORT`
- `README.md` - dashboard section
- `tests/test_learned.py`, `tests/test_store.py`, `tests/test_route_api.py`, `tests/test_multimodal.py`,
  `tests/test_tools.py` - tests for the changes above

Read only: `neuroroute/types.py`, `neuroroute/telemetry/cost.py`,
`benchmark/plots.py`, `benchmark/run_eval.py` (results format).
