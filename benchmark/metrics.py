"""Benchmark metrics: accuracy (with a 95% interval), cost, latency percentiles, escalation
rate, and the perfect-router, confidence and difficulty breakdowns."""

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


def wilson_interval(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for an accuracy of correct/n ((0, 0) for no items)."""
    if not n:
        return 0.0, 0.0
    p = correct / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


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
        "accuracy_ci95": list(wilson_interval(sum(r.correct for r in evaluated), n)),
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


ORACLE_TIERS = ("fixed_small", "fixed_mid", "fixed_large")
CONFIDENCE_BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01))


def oracle(records: list[ItemResult], tiers: tuple[str, ...] = ORACLE_TIERS) -> dict | None:
    """A perfect router: per item, the cheapest fixed tier that answered correctly (the
    cheapest tier's cost when none did). None unless every tier answered every item."""
    rows = {(r.system, r.item_id): r for r in records if r.status != "skipped"}
    items = sorted({r.item_id for r in records if r.system == tiers[0] and r.status != "skipped"})
    if not items or any((t, i) not in rows for t in tiers for i in items):
        return None
    correct, cost = 0, 0.0
    for item in items:
        hit = next((rows[(t, item)] for t in tiers if rows[(t, item)].correct), None)
        correct += hit is not None
        cost += (hit or rows[(tiers[0], item)]).cost_usd
    n = len(items)
    return {"n": n, "correct": correct, "accuracy": correct / n, "avg_cost_usd": cost / n}


def saving_captured(
    metrics: dict[str, dict[str, Any]], perfect: dict | None, system: str,
    baseline: str = "fixed_large",
) -> float | None:  # fmt: skip
    """Share (%) of the perfect router's saving against `baseline` that `system` achieves."""
    if perfect is None or system not in metrics or baseline not in metrics:
        return None
    base = metrics[baseline]["overall"]["avg_cost_usd"]
    possible = base - perfect["avg_cost_usd"]
    if possible <= 0:
        return None
    return 100 * (base - metrics[system]["overall"]["avg_cost_usd"]) / possible


def calibration(records: list[ItemResult]) -> list[dict[str, Any]]:
    """Accuracy per reported-confidence bucket (answers that ran, errors excluded)."""
    rows = [r for r in records if r.status == "ok" and r.confidence is not None]
    out = []
    for low, high in CONFIDENCE_BUCKETS:
        group = [r for r in rows if low <= r.confidence < high]
        if group:
            out.append({
                "low": low, "high": min(high, 1.0), "n": len(group),
                "accuracy": sum(r.correct for r in group) / len(group),
                "avg_confidence": sum(r.confidence or 0.0 for r in group) / len(group),
            })  # fmt: skip
    return out


def by_difficulty(records: list[ItemResult], difficulty: dict[str, int]) -> dict[int, dict]:
    """summarize() per analyzer difficulty (items without a difficulty are left out)."""
    groups: dict[int, list[ItemResult]] = defaultdict(list)
    for r in records:
        if r.item_id in difficulty:
            groups[difficulty[r.item_id]].append(r)
    return {d: summarize(rows) for d, rows in sorted(groups.items())}


def analysis(
    records: list[ItemResult], metrics: dict[str, dict[str, Any]],
    difficulty: dict[str, int] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Perfect router, saving captured, confidence buckets and difficulty breakdown."""
    perfect = oracle(records)
    ours = [s for s in metrics if s.startswith("neuroroute")]
    by_system: dict[str, list[ItemResult]] = defaultdict(list)
    for r in records:
        by_system[r.system].append(r)
    return {
        "oracle": perfect,
        "saving_captured_pct": {s: saving_captured(metrics, perfect, s) for s in ours},
        "calibration": {s: calibration(by_system[s]) for s in ours},
        "by_difficulty": {
            s: by_difficulty(rows, difficulty) for s, rows in by_system.items()
        } if difficulty else {},
    }  # fmt: skip
