## 1. Backend support

- [x] 1.1 Add `recent(limit)` to the memory and Postgres telemetry stores; verify in `tests/test_store.py`
- [x] 1.2 Add `GET /telemetry/recent`; verify in `tests/test_route_api.py`
- [x] 1.3 Add `pypdf`, the `pdf_text` tool and PDF nodes in the conversion graph; verify in `tests/test_tools.py` and `tests/test_multimodal.py`

## 2. Dashboard

- [x] 2.1 Implement `dashboard/data.py` (API client, latest results loader, node table, telemetry table, counterfactual); verify in `tests/test_dashboard_data.py`
- [x] 2.2 Implement `dashboard/graph_view.py` (route DAG and figure); verify in `tests/test_graph_view.py`
- [x] 2.3 Implement `dashboard/app.py` with Live, Benchmark and Telemetry tabs
- [x] 2.4 Add the `dashboard` compose service, Streamlit config, env vars and README section

## 3. Verify and record

- [x] 3.1 Run `uv run pytest -q`, `uv run ruff check . --fix`, `uv run ruff format .`; all pass
- [x] 3.2 Run the stack, route one query from the dashboard and check all three tabs render (API and dashboard run with uvicorn/streamlit; a text, a PDF and an escalating query routed; all tabs render without errors)
- [x] 3.2a Record telemetry events for the learned router node (found during 3.2); verify in `tests/test_learned.py`
- [x] 3.3 Run `graphify update .` and confirm the new modules with `graphify explain`
