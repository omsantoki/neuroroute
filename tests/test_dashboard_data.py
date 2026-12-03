from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from dashboard import data
from neuroroute.telemetry.cost import ModelPrice, PriceTable

PRICES = PriceTable({"big": ModelPrice(input=10.0, output=40.0)})


def overall(acc: float, cost: float, p50: float, esc: float = 0.0, n: int = 10) -> dict:
    return {"n": n, "skipped": 0, "errors": 0, "correct": int(acc * n), "accuracy": acc,
            "total_cost_usd": cost * n, "avg_cost_usd": cost, "avg_latency_ms": p50,
            "p50_latency_ms": p50, "p95_latency_ms": 2 * p50, "escalated_pct": esc,
            "avg_calls": 1.0}  # fmt: skip


def report() -> dict:
    metrics = {
        "neuroroute": {"overall": overall(0.9, 0.001, 4000, 20),
                       "by_category": {"math": overall(0.8, 0.001, 4000, n=5)}},
        "fixed_large": {"overall": overall(0.95, 0.004, 2000),
                        "by_category": {"code": overall(1.0, 0.004, 2000, n=4),
                                        "math": overall(0.9, 0.004, 2000, n=5)}},
    }  # fmt: skip
    return {"meta": {"timestamp": "20261202T000000Z"}, "metrics": metrics,
            "metrics_by_split": {"test": metrics}, "headline": {}, "records": []}  # fmt: skip


def test_latest_results_picks_newest_stamp(tmp_path: Path) -> None:
    for name in (
        "20261201T090000Z.json",
        "20261202T080000Z.json",
        "20261130T230000Z.json",
        "20261203T000000Z_latency.html",
        "notes.json",
    ):
        (tmp_path / name).write_text("{}")  # fmt: skip
    assert [p.name for p in data.list_results(tmp_path)] == [
        "20261202T080000Z.json",
        "20261201T090000Z.json",
        "20261130T230000Z.json",
    ]
    assert data.latest_results(tmp_path).name == "20261202T080000Z.json"
    assert data.latest_results(tmp_path / "missing") is None


def test_load_results_validates_shape(tmp_path: Path) -> None:
    good = tmp_path / "20261202T080000Z.json"
    good.write_text(json.dumps(report()))
    assert data.load_results(good)["meta"]["timestamp"] == "20261202T000000Z"
    bad = tmp_path / "20261202T090000Z.json"
    bad.write_text(json.dumps({"meta": {}}))
    with pytest.raises(ValueError, match="metrics"):
        data.load_results(bad)


def test_splits_metrics_and_headline() -> None:
    r = report()
    assert data.splits(r) == ["all", "test"]
    metrics = data.metrics_for(r, "test")
    assert data.neuroroute_systems(metrics) == ["neuroroute"]
    head = data.headline(metrics, "neuroroute")
    assert head["cost_saving_pct"] == pytest.approx(75.0)
    assert head["accuracy_delta_pts"] == pytest.approx(-5.0)
    assert head["p50_latency_change_pct"] == pytest.approx(100.0)
    assert head["escalated_pct"] == 20 and head["p50_latency_s"] == 4.0
    assert data.headline(metrics, "neuroroute", "fixed_large_full") is None


def test_summary_and_category_frames() -> None:
    metrics = report()["metrics"]
    summary = data.summary_frame(metrics)
    assert list(summary["system"]) == ["neuroroute", "fixed_large"]
    assert summary.loc[0, "accuracy_pct"] == pytest.approx(90.0)
    assert summary.loc[1, "p95_latency_s"] == 4.0
    acc, counts = data.category_frame(metrics)
    assert list(acc.index) == ["code", "math"]
    assert acc.loc["math", "neuroroute"] == pytest.approx(80.0)
    assert acc.isna().loc["code", "neuroroute"] and counts.loc["code", "fixed_large"] == 4


def test_node_and_attempt_frames() -> None:
    result = {
        "nodes": [
            {"node_id": "vision_0", "kind": "vision", "model": "openai:v", "cost_usd": 0.002},
            {"node_id": "t2_s1", "kind": "llm", "model": "openai:m", "tokens_in": 10,
             "tokens_out": 5, "cost_usd": 0.001, "latency_ms": 900.0, "confidence": None},
        ],
        "attempts": [{"tier": 2, "model": "openai:m", "confidence": 0.8, "cost_usd": 0.001}],
    }  # fmt: skip
    frame = data.node_frame(result)
    assert list(frame["node"]) == ["vision_0", "t2_s1"]
    assert frame["tier"].isna()[0] and frame["tier"][1] == 2
    assert frame.loc[1, "tokens_out"] == 5 and frame.loc[0, "error"] == ""
    assert data.node_frame({}).empty
    assert data.attempt_frame(result).loc[0, "confidence"] == 0.8


def query_row(qid: str, cost: float, events: list[dict], path: list[str] | None = None) -> dict:
    return {"query_id": qid, "query": "q\nline", "mode": "balanced", "total_cost_usd": cost,
            "total_latency_ms": 100.0, "confidence": 0.9, "escalations": 0,
            "stop_reason": "confident", "path": path or [], "cache_hit": False,
            "created_at": "2026-12-02T10:00:00+00:00", "events": events}  # fmt: skip


def llm(node: str, tin: int, tout: int, cost: float = 0.0) -> dict:
    return {"node_id": node, "kind": "llm", "tokens_in": tin, "tokens_out": tout,
            "cost_usd": cost}  # fmt: skip


def test_telemetry_frame() -> None:
    row = query_row("a", 0.001, [], path=["rag", "t1_s1", "t1_check", "t2_s1", "t2_check"])
    frame = data.telemetry_frame([row])
    assert frame.loc[0, "tiers"] == "t1 -> t2" and frame.loc[0, "query"] == "q line"
    assert str(frame.loc[0, "time"].tz) == "UTC"
    assert list(data.events_frame(query_row("b", 0, [llm("t1_s1", 1, 2)]))["node_id"]) == ["t1_s1"]


def test_savings_matches_spec_example() -> None:
    # Two tier 1 queries costing $0.0002 in total; each tier 3 estimate is $0.002.
    events = [llm("t1_s1", 100, 25), llm("t1_s2", 100, 30)]
    queries = [query_row("a", 0.0001, events), query_row("b", 0.0001, events)]
    saved = data.savings(queries, "openai:big", PRICES)
    assert saved.always_large_usd == pytest.approx(0.004)
    assert saved.saved_usd == pytest.approx(0.0038)
    assert saved.saved_pct == pytest.approx(95.0)
    assert saved.priced_queries == 2


def test_savings_uses_first_attempt_and_skips_conversion() -> None:
    events = [
        {"node_id": "vision_0", "kind": "vision", "cost_usd": 0.01},
        llm("t2_s1", 1000, 1000),
        llm("t1_s1", 100, 0),
    ]
    saved = data.savings([query_row("a", 0.0105, events)], "big", PRICES)
    assert saved.always_large_usd == pytest.approx(0.001)  # t1_s1 tokens only
    assert saved.actual_usd == pytest.approx(0.0005)  # vision cost excluded


def test_savings_unpriced_or_no_llm() -> None:
    queries = [query_row("a", 0.001, [llm("t1_s1", 10, 10)])]
    unpriced = data.savings(queries, "openai:unknown", PRICES)
    assert unpriced.always_large_usd is None and unpriced.saved_pct is None
    assert data.savings(queries, "", PRICES).saved_usd is None
    no_llm = data.savings([query_row("b", 0.0, [])], "big", PRICES)
    assert no_llm.priced_queries == 0 and no_llm.saved_pct is None


def test_api_client_routes_and_reports_errors() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/route":
            return httpx.Response(200, json={"answer": "4"})
        if request.url.path == "/route/upload":
            return httpx.Response(
                502, json={"detail": {"message": "no usable answer", "errors": ["t1_s1: timeout"]}}
            )
        return httpx.Response(422, json={"detail": [{"msg": "limit too large"}]})

    client = data.ApiClient("http://api.test/", transport=httpx.MockTransport(handler))
    assert client.route("2+2?", "cheap") == {"answer": "4"}
    assert json.loads(seen[0].content) == {"query": "2+2?", "mode": "cheap", "use_cache": True}
    with pytest.raises(data.ApiError, match="502: no usable answer; t1_s1: timeout"):
        client.route("q", "best", [("a.pdf", b"%PDF", "application/pdf")])
    assert b'filename="a.pdf"' in seen[1].content
    with pytest.raises(data.ApiError, match="limit too large"):
        client.recent(1000)


def test_api_client_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = data.ApiClient("http://api.test", transport=httpx.MockTransport(refuse))
    with pytest.raises(data.ApiError, match="cannot reach the API at http://api.test"):
        client.health()
    monkeypatch.setenv("NEUROROUTE_API_URL", "http://example:9000/")
    assert data.api_url() == "http://example:9000"
    monkeypatch.setenv("NEUROROUTE_API_URL", "")
    assert data.api_url() == data.DEFAULT_API_URL


def test_api_client_feedback_and_cache_flag() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "recorded", "cache_evicted": True})

    client = data.ApiClient("http://api.test", transport=httpx.MockTransport(handler))
    client.route("hi", "best", use_cache=False)
    assert json.loads(seen[0].content)["use_cache"] is False
    assert client.feedback("q1", False)["cache_evicted"] is True
    assert seen[1].url.path == "/feedback"
    assert json.loads(seen[1].content) == {"query_id": "q1", "correct": False}


def test_demo_queries(tmp_path) -> None:
    run = tmp_path / "demo_run.json"
    run.write_text(json.dumps({"runs": [{"query": "a"}, {"query": "b"}]}))
    assert data.demo_queries(run) == ["a", "b"]
    assert data.demo_queries(tmp_path / "missing.json") == []
    (tmp_path / "bad.json").write_text("not json")
    assert data.demo_queries(tmp_path / "bad.json") == []
