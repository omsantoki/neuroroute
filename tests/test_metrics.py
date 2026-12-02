from __future__ import annotations

import pytest

from benchmark.metrics import comparison, compute_metrics, percentile, summarize
from benchmark.schema import ItemResult


def rec(system="s", category="math", correct=True, latency=100.0, cost=0.01, esc=0, status="ok"):
    return ItemResult(system=system, item_id=f"{system}-{latency}-{category}", category=category,
                      correct=correct, latency_ms=latency, cost_usd=cost, escalations=esc,
                      status=status)  # fmt: skip


def test_metric_math_from_spec() -> None:
    rows = [rec(latency=100, correct=True), rec(latency=200, correct=False),
            rec(latency=300, correct=True), rec(latency=400, correct=False)]  # fmt: skip
    summary = summarize(rows)
    assert summary["accuracy"] == 0.5
    assert summary["p50_latency_ms"] == pytest.approx(250)
    assert summary["p95_latency_ms"] == pytest.approx(385)
    assert summary["avg_cost_usd"] == pytest.approx(0.01)
    assert summary["total_cost_usd"] == pytest.approx(0.04)


def test_skipped_are_excluded_and_counted() -> None:
    rows = [rec(correct=True), rec(status="skipped", correct=False, latency=9999)]
    summary = summarize(rows)
    assert summary["n"] == 1 and summary["skipped"] == 1
    assert summary["accuracy"] == 1.0 and summary["p95_latency_ms"] == 100


def test_errors_count_as_incorrect() -> None:
    summary = summarize([rec(correct=False, status="error"), rec(correct=True, latency=50)])
    assert summary["errors"] == 1 and summary["accuracy"] == 0.5


def test_escalation_rate_and_by_category() -> None:
    rows = [rec(esc=1), rec(esc=0, latency=1), rec(category="code", esc=2, latency=2),
            rec(system="b", latency=3)]  # fmt: skip
    metrics = compute_metrics(rows)
    assert metrics["s"]["overall"]["escalated_pct"] == pytest.approx(200 / 3)
    assert set(metrics["s"]["by_category"]) == {"code", "math"}
    assert metrics["s"]["by_category"]["code"]["escalated_pct"] == 100
    assert metrics["b"]["overall"]["n"] == 1


def test_empty_inputs() -> None:
    assert percentile([], 50) == 0.0
    assert summarize([])["accuracy"] == 0.0


def test_comparison() -> None:
    metrics = compute_metrics([rec(system="nr", cost=0.002, latency=100),
                               rec(system="big", cost=0.02, latency=200)])  # fmt: skip
    deltas = comparison(metrics, "nr", "big")
    assert deltas["cost_saving_pct"] == pytest.approx(90)
    assert deltas["accuracy_delta_pts"] == 0
    assert deltas["p50_latency_change_pct"] == pytest.approx(-50)
    assert comparison(metrics, "nr", "missing") is None
