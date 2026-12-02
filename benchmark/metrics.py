"""Benchmark metrics: accuracy, cost, latency percentiles and escalation rate."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import numpy as np

from benchmark.schema import ItemResult


def percentile(values: Iterable[float], q: float) -> float:
    """Linear-interpolated percentile (numpy default); 0.0 for no values."""
    data = list(values)
    return float(np.percentile(data, q)) if data else 0.0


def summarize(records: list[ItemResult]) -> dict[str, Any]:
    """Metrics over one group of records. Skipped items are counted but excluded."""
    evaluated = [r for r in records if r.status != "skipped"]
    n = len(evaluated)
    costs = [r.cost_usd for r in evaluated]
    latencies = [r.latency_ms for r in evaluated]
    return {
        "n": n,
        "skipped": len(records) - n,
        "errors": sum(r.status == "error" for r in evaluated),
        "correct": sum(r.correct for r in evaluated),
        "accuracy": (sum(r.correct for r in evaluated) / n) if n else 0.0,
        "total_cost_usd": float(sum(costs)),
        "avg_cost_usd": (float(sum(costs)) / n) if n else 0.0,
        "avg_latency_ms": (float(sum(latencies)) / n) if n else 0.0,
        "p50_latency_ms": percentile(latencies, 50),
        "p95_latency_ms": percentile(latencies, 95),
        "escalated_pct": (100.0 * sum(r.escalations > 0 for r in evaluated) / n) if n else 0.0,
        "avg_calls": (sum(r.calls for r in evaluated) / n) if n else 0.0,
    }


def compute_metrics(records: list[ItemResult]) -> dict[str, dict[str, Any]]:
    """{system: {"overall": {...}, "by_category": {category: {...}}}}."""
    by_system: dict[str, list[ItemResult]] = defaultdict(list)
    for record in records:
        by_system[record.system].append(record)
    metrics: dict[str, dict[str, Any]] = {}
    for system, rows in by_system.items():
        by_category: dict[str, list[ItemResult]] = defaultdict(list)
        for row in rows:
            by_category[row.category].append(row)
        metrics[system] = {
            "overall": summarize(rows),
            "by_category": {cat: summarize(r) for cat, r in sorted(by_category.items())},
        }
    return metrics


def comparison(
    metrics: dict[str, dict[str, Any]], system: str, baseline: str
) -> dict[str, float] | None:
    """Headline deltas of `system` against `baseline` (None if either is missing)."""
    if system not in metrics or baseline not in metrics:
        return None
    a, b = metrics[system]["overall"], metrics[baseline]["overall"]
    cost_saving = 1 - a["avg_cost_usd"] / b["avg_cost_usd"] if b["avg_cost_usd"] else 0.0
    p50_change = a["p50_latency_ms"] / b["p50_latency_ms"] - 1 if b["p50_latency_ms"] else 0.0
    return {
        "cost_saving_pct": 100 * cost_saving,
        "accuracy_delta_pts": 100 * (a["accuracy"] - b["accuracy"]),
        "p50_latency_change_pct": 100 * p50_change,
    }
