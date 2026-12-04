"""NeuroRoute dashboard: live routing, benchmark comparison and telemetry.

uv run streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # `streamlit run` puts only dashboard/ on the path
    sys.path.insert(0, str(ROOT))

from benchmark.plots import cost_accuracy_figure, latency_figure  # noqa: E402
from dashboard import charts, data  # noqa: E402
from dashboard.graph_view import build_route_dag, dag_figure  # noqa: E402

# The gateway decides the path; the live view always uses the default policy.
ROUTE_MODE = "balanced"
UPLOAD_TYPES = ["png", "jpg", "jpeg", "gif", "webp", "mp3", "wav", "m4a", "ogg", "flac", "pdf"]
STOP_REASONS = {
    "confident": "confident",
    "max_tier": "reached top tier",
    "budget_cost": "cost cap",
    "budget_latency": "latency cap",
    "error": "error",
}
MONEY = "$%.6f"

st.set_page_config(page_title="NeuroRoute", layout="wide")


@st.cache_resource
def client() -> data.ApiClient:
    return data.ApiClient()


@st.cache_data(ttl=30, show_spinner=False)
def health() -> dict[str, Any] | None:
    try:
        return client().health()
    except data.ApiError:
        return None


@st.cache_data(show_spinner=False)
def results(path: str, mtime: float) -> dict[str, Any]:
    return data.load_results(Path(path))


def fmt_cost(value: float) -> str:
    return f"${value:.5f}" if value < 0.01 else f"${value:.4f}"


def sidebar() -> dict[str, Any] | None:
    info = health()
    with st.sidebar:
        st.markdown("### NeuroRoute")
        st.caption(f"API: `{client().base_url}`")
        if info is None:
            st.error("API unreachable")
            return None
        st.success(f"API ok · telemetry: {info.get('telemetry', '?')}")
        models = {k: v for k, v in (info.get("models") or {}).items() if v}
        if models:
            st.markdown("**Models**")
            st.dataframe(
                [{"role": k, "model": v} for k, v in models.items()],
                hide_index=True, width="stretch",
            )  # fmt: skip
    return info


# -- live -----------------------------------------------------------------------


def live_tab() -> None:
    examples = data.demo_queries()
    example = ""
    if examples:
        example = st.selectbox(
            "Demo queries (preloaded in the cache by `scripts/demo_seed.py load`)",
            ["", *examples], format_func=lambda q: q or "Type your own query",
        )  # fmt: skip
    st.caption(
        "Routing is automatic: the gateway rates each query's difficulty and risk, picks the "
        "model, tools and checks, and moves up a tier only when it is not confident."
    )
    with st.form("route"):
        query = st.text_area(
            "Query", value=example, height=110, placeholder="Ask anything...",
            key=f"query_{examples.index(example) if example else 'own'}",
        )  # fmt: skip
        left, right = st.columns([1, 3])
        use_cache = left.checkbox(
            "Use cache", value=True, help="Uploads are never cached."
        )  # fmt: skip
        uploads = right.file_uploader(
            "Attachments (image, audio or PDF)", type=UPLOAD_TYPES, accept_multiple_files=True
        )
        submitted = st.form_submit_button("Route", type="primary")
    if submitted:
        if not query.strip():
            st.warning("Enter a query first.")
        else:
            files = [(f.name, f.getvalue(), f.type or "") for f in uploads or []]
            with st.spinner("Routing..."):
                try:
                    st.session_state["last_route"] = client().route(
                        query, ROUTE_MODE, files, use_cache=use_cache
                    )
                    st.session_state.pop("route_error", None)
                except data.ApiError as exc:
                    st.session_state["route_error"] = str(exc)
    if error := st.session_state.get("route_error"):
        st.error(error)
    if result := st.session_state.get("last_route"):
        show_route(result)


def show_route(result: dict[str, Any]) -> None:
    cols = st.columns(5)
    cols[0].metric("Confidence", f"{result['confidence']:.2f}")
    cols[1].metric("Cost", fmt_cost(result["total_cost_usd"]))
    cols[2].metric("Latency", f"{result['total_latency_ms'] / 1000:.2f} s")
    cols[3].metric("Escalations", result["escalations"])
    stopped = "cache hit" if result.get("cache_hit") else STOP_REASONS.get(result["stop_reason"])
    cols[4].metric("Stopped because", stopped or "?")

    st.markdown("#### Answer")
    if result.get("cache_hit"):
        st.info(
            f"Served from the cache: this is the answer of query "
            f"`{(result.get('cached_from') or '?')[:8]}`. No model was called."
        )
    with st.container(border=True):
        st.markdown(result["answer"] or "_no answer_")
    for note in result.get("notes", []):
        st.caption(f"Note: {note}")
    feedback_buttons(result["query_id"])

    st.markdown("#### Execution graph")
    st.plotly_chart(dag_figure(build_route_dag(result)), theme=None, width="stretch")
    st.caption(
        "Left to right in execution order. Dashed orange lines are escalations; hollow "
        "markers did not run; a cross marks a node that failed. Hover a node for details."
    )

    st.markdown("#### Nodes")
    st.dataframe(
        data.node_frame(result), hide_index=True, width="stretch",
        column_config={
            "cost_usd": st.column_config.NumberColumn("cost", format=MONEY),
            "latency_ms": st.column_config.NumberColumn("latency (ms)", format="%.0f"),
            "confidence": st.column_config.NumberColumn(format="%.2f"),
        },
    )  # fmt: skip
    with st.expander("Attempts and query profile"):
        st.dataframe(
            data.attempt_frame(result), hide_index=True, width="stretch",
            column_config={
                "cost_usd": st.column_config.NumberColumn("cost", format=MONEY),
                "latency_ms": st.column_config.NumberColumn("latency (ms)", format="%.0f"),
                "confidence": st.column_config.NumberColumn(format="%.2f"),
            },
        )  # fmt: skip
        st.json(result.get("profile") or {}, expanded=False)


def feedback_buttons(query_id: str) -> None:
    sent = st.session_state.setdefault("feedback", {})
    if query_id in sent:
        st.caption(sent[query_id])
        return
    st.caption("Was this answer correct? Labels are used to retrain the router.")
    left, right, _ = st.columns([1, 1, 6])
    choice = None
    if left.button("Correct", key=f"ok_{query_id}", width="stretch"):
        choice = True
    if right.button("Wrong", key=f"bad_{query_id}", width="stretch"):
        choice = False
    if choice is None:
        return
    try:
        reply = client().feedback(query_id, choice)
    except data.ApiError as exc:
        st.error(str(exc))
        return
    message = f"Recorded as {'correct' if choice else 'wrong'}."
    if reply.get("cache_evicted"):
        message += " The cached answer was removed, so the next request is routed again."
    sent[query_id] = message
    st.rerun()


# -- benchmark ----------------------------------------------------------------


def benchmark_tab() -> None:
    files = data.list_results()
    if not files:
        st.info(
            "No benchmark results yet. Run `uv run python -m benchmark.run_eval` "
            "to create `benchmark/results/<timestamp>.json`."
        )
        return
    top = st.columns([2, 1, 1])
    path = top[0].selectbox("Results file", files, format_func=lambda p: p.name)
    report = results(str(path), path.stat().st_mtime)
    split = top[1].radio(
        "Items", data.splits(report), horizontal=True,
        format_func=lambda s: "all" if s == "all" else f"{s} split",
    )  # fmt: skip
    metrics = data.metrics_for(report, split)
    systems = data.neuroroute_systems(metrics)
    if not systems:
        st.warning("This results file has no NeuroRoute run.")
        return
    default = systems.index("neuroroute") if "neuroroute" in systems else 0
    system = top[2].selectbox("NeuroRoute run", systems, index=default)
    meta = report["meta"]
    n = next(iter(metrics.values()))["overall"]["n"]
    st.caption(f"{n} items · run {meta.get('timestamp')} · commit `{meta.get('commit') or 'n/a'}`")

    head = data.headline(metrics, system)
    if head is None:
        st.warning("fixed_large is not in this results file, so there is nothing to compare.")
    else:
        cards = st.columns(4)
        cards[0].metric(
            "Cost per query", fmt_cost(head["avg_cost_usd"]),
            f"{-head['cost_saving_pct']:.1f}% vs fixed_large", delta_color="inverse",
        )  # fmt: skip
        cards[1].metric(
            "Accuracy", f"{head['accuracy']:.1f}%",
            f"{head['accuracy_delta_pts']:+.1f} pts vs fixed_large",
        )  # fmt: skip
        cards[2].metric(
            "p50 latency", f"{head['p50_latency_s']:.2f} s",
            f"{head['p50_latency_change_pct']:+.0f}% vs fixed_large", delta_color="inverse",
        )  # fmt: skip
        cards[3].metric("Escalated", f"{head['escalated_pct']:.0f}%", "of queries", "off")

    view = {"metrics": metrics}
    left, right = st.columns(2)
    left.plotly_chart(cost_accuracy_figure(view), theme=None, width="stretch")
    right.plotly_chart(latency_figure(view), theme=None, width="stretch")
    left, right = st.columns(2)
    left.plotly_chart(charts.escalation_figure(metrics), theme=None, width="stretch")
    accuracy, counts = data.category_frame(metrics)
    right.plotly_chart(charts.category_figure(accuracy, counts), theme=None, width="stretch")
    with st.expander("Summary table"):
        st.dataframe(
            data.summary_frame(metrics), hide_index=True, width="stretch",
            column_config={
                "accuracy_pct": st.column_config.NumberColumn("accuracy", format="%.1f%%"),
                "avg_cost_usd": st.column_config.NumberColumn("avg cost", format=MONEY),
                "total_cost_usd": st.column_config.NumberColumn("total cost", format="$%.4f"),
                "p50_latency_s": st.column_config.NumberColumn("p50 (s)", format="%.2f"),
                "p95_latency_s": st.column_config.NumberColumn("p95 (s)", format="%.2f"),
                "escalated_pct": st.column_config.NumberColumn("escalated", format="%.0f%%"),
            },
        )  # fmt: skip


# -- telemetry ------------------------------------------------------------------


def telemetry_tab(info: dict[str, Any] | None) -> None:
    top = st.columns([3, 1])
    limit = top[0].slider("Recent queries", 10, 500, 100, step=10)
    if top[1].button("Refresh", width="stretch"):
        st.rerun()
    try:
        payload = client().recent(limit)
    except data.ApiError as exc:
        st.error(str(exc))
        return
    queries = payload.get("queries", [])
    st.caption(f"Telemetry backend: {payload.get('backend', '?')}")
    if not queries:
        st.info("No routed queries yet. Send one from the Live tab.")
        return

    tier3 = ((info or {}).get("models") or {}).get("tier3", "")
    saved = data.savings(queries, tier3)
    cards = st.columns(4)
    cards[0].metric("Queries", saved.queries)
    cards[1].metric("Actual cost", fmt_cost(saved.actual_usd))
    if saved.always_large_usd is None:
        cards[2].metric("Always-large estimate", "unavailable")
        cards[3].metric("Saved", "unavailable")
        st.caption(f"No price for the tier 3 model `{tier3 or 'unset'}` in telemetry/prices.yaml.")
    else:
        cards[2].metric("Always-large estimate", fmt_cost(saved.always_large_usd))
        pct = saved.saved_pct
        cards[3].metric(
            "Saved (estimate)", fmt_cost(saved.saved_usd or 0.0),
            f"{pct:.0f}%" if pct is not None else None,
        )  # fmt: skip
        st.caption(
            f"Estimate: each query's first answer sample re-priced at `{tier3}` rates "
            f"({saved.priced_queries} of {saved.queries} queries had a model call). "
            "Attachment conversion costs are left out of both sides, and cache hits "
            "(no model call) are not counted, so the real saving is higher. "
            "Measured comparisons are on the Benchmark tab."
        )

    frame = data.telemetry_frame(queries)
    st.dataframe(
        frame.drop(columns=["query_id"]), hide_index=True, width="stretch",
        column_config={
            "time": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm:ss"),
            "query": st.column_config.TextColumn(width="large"),
            "confidence": st.column_config.NumberColumn(format="%.2f"),
            "cost_usd": st.column_config.NumberColumn("cost", format=MONEY),
            "latency_ms": st.column_config.NumberColumn("latency (ms)", format="%.0f"),
        },
    )  # fmt: skip
    labels = {q["query_id"]: f"{(q.get('query') or '')[:70]} · {q['query_id'][:8]}"
              for q in queries}  # fmt: skip
    chosen = st.selectbox("Node events for", list(labels), format_func=labels.get)
    match = next(q for q in queries if q["query_id"] == chosen)
    st.dataframe(
        data.events_frame(match), hide_index=True, width="stretch",
        column_config={"cost_usd": st.column_config.NumberColumn("cost", format=MONEY)},
    )  # fmt: skip


def main() -> None:
    info = sidebar()
    st.title("NeuroRoute")
    live, bench, telemetry = st.tabs(["Live", "Benchmark", "Telemetry"])
    with live:
        if info is None:
            st.error(
                f"Cannot reach the API at {client().base_url}. Start it with "
                "`docker compose up api` or set NEUROROUTE_API_URL."
            )
        live_tab()
    with bench:
        benchmark_tab()
    with telemetry:
        telemetry_tab(info)


main()
