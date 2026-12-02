"""Fit confidence weights and per-mode thresholds on the benchmark's train split.

    uv run python -m neuroroute.confidence.calibrate collect     # real model calls
    uv run python -m neuroroute.confidence.calibrate fit --write # offline

`collect` runs a tier 1 and a tier 2 attempt (with the LLM verifier forced on) for each
train-split item and stores every confidence component together with whether that
attempt's answer was correct. `fit` grid-searches the combiner weights for the best
ranking (ROC AUC), enables the verifier only on tiers where it improves AUC, and picks
each mode's threshold as the lowest one whose precision reaches the mode's target.
The result is written to `planner/calibration.yaml`, which `load_policy` overlays.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from neuroroute.confidence.basic import combine_components
from neuroroute.planner.policy import CALIBRATION_NAME, DEFAULT_POLICY_PATH, ConfidencePolicy

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROWS = ROOT / "benchmark" / "cache" / "calibration_rows.jsonl"
TARGET_PRECISION = {"cheap": 0.85, "balanced": 0.92, "best": 0.97}
MIN_VERIFIER_GAIN = 0.02
GRID = {
    "agreement_weight": [0.5, 0.8, 1.0],
    "format_weight": [0.1, 0.2],
    "verifier_weight": [0.0, 0.5, 1.0, 2.0],
    "retrieval_weight": [0.0, 0.2],
    "hard_check_weight": [0.0, 0.3, 0.6],
    "hard_fail_cap": [0.2, 0.3],
}


# -- fitting (offline) --------------------------------------------------------


def auc(scores: list[float], labels: list[bool]) -> float:
    """ROC AUC; 0.5 when only one class is present."""
    if len(set(labels)) < 2:
        return 0.5
    from sklearn.metrics import roc_auc_score

    return float(roc_auc_score(labels, scores))


def score_rows(rows: list[dict[str, Any]], policy: ConfidencePolicy, verifier: bool) -> list[float]:
    scores = []
    for row in rows:
        components = dict(row["components"])
        if not verifier:
            components.pop("verifier", None)
        scores.append(combine_components(components, policy))
    return scores


def pick_threshold(scores: list[float], labels: list[bool], target: float) -> float:
    """Lowest threshold whose precision (share correct among scores >= t) reaches target."""
    for threshold in sorted(set(scores)):
        kept = [label for score, label in zip(scores, labels, strict=True) if score >= threshold]
        if kept and sum(kept) / len(kept) >= target:
            return round(threshold, 4)
    return 0.99  # never confident enough: always escalate


def fit_rows(rows: list[dict[str, Any]], base: ConfidencePolicy) -> dict[str, Any]:
    if not rows:
        raise ValueError("no calibration rows")
    labels = [bool(r["correct"]) for r in rows]
    best: tuple[float, float, ConfidencePolicy] | None = None
    keys = list(GRID)
    for values in itertools.product(*(GRID[k] for k in keys)):
        candidate = base.model_copy(update=dict(zip(keys, values, strict=True)))
        if candidate.agreement_weight + candidate.format_weight <= 0:
            continue
        score = auc(score_rows(rows, candidate, verifier=True), labels)
        # Prefer higher AUC, then the cheaper (lower) verifier weight.
        rank = (round(score, 4), -candidate.verifier_weight)
        if best is None or rank > (best[0], best[1]):
            best = (rank[0], rank[1], candidate)
    assert best is not None
    policy = best[2]

    tiers: dict[int, dict[str, Any]] = {}
    for tier in sorted({int(r["tier"]) for r in rows}):
        tier_rows = [r for r in rows if int(r["tier"]) == tier]
        tier_labels = [bool(r["correct"]) for r in tier_rows]
        with_verifier = auc(score_rows(tier_rows, policy, True), tier_labels)
        without = auc(score_rows(tier_rows, policy, False), tier_labels)
        use = policy.verifier_weight > 0 and with_verifier - without >= MIN_VERIFIER_GAIN
        tiers[tier] = {
            "verify": use,
            "auc_with_verifier": with_verifier,
            "auc_without": without,
            "rows": len(tier_rows),
            "accuracy": sum(tier_labels) / len(tier_labels),
        }

    # Thresholds use the scores the router will actually compute (verifier only where on).
    final_scores = []
    for row in rows:
        final_scores += score_rows([row], policy, verifier=tiers[int(row["tier"])]["verify"])
    modes = {m: {"threshold": pick_threshold(final_scores, labels, t)}
             for m, t in TARGET_PRECISION.items()}  # fmt: skip
    weights = {k: getattr(policy, k) for k in keys}
    return {
        "confidence": weights,
        "modes": modes,
        "tiers": {t: {"verify": v["verify"]} for t, v in tiers.items()},
        "meta": {
            "fitted_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "rows": len(rows),
            "auc": best[0],
            "target_precision": TARGET_PRECISION,
            "per_tier": tiers,
        },
    }


def write_calibration(calibration: dict[str, Any], path: Path | None = None) -> Path:
    path = path or DEFAULT_POLICY_PATH.with_name(CALIBRATION_NAME)
    header = (
        "# Generated by `python -m neuroroute.confidence.calibrate fit --write`. Do not edit.\n"
    )
    path.write_text(header + yaml.safe_dump(calibration, sort_keys=False))
    return path


# -- collection (real model calls) --------------------------------------------


async def collect(dataset: Path, out: Path, limit: int | None = None) -> int:
    from benchmark.checkers import Checker, Judge
    from benchmark.datasets.build import load_items
    from benchmark.systems import CACHE_DIR
    from neuroroute.analyzer.heuristics import analyze
    from neuroroute.api.main import build_router
    from neuroroute.config import get_settings
    from neuroroute.executor.runner import DagRunner, RunContext
    from neuroroute.planner.graph_builder import build_attempt_graph
    from neuroroute.telemetry.store import MemoryTelemetryStore

    settings = get_settings()
    ladder, resources = build_router(settings, MemoryTelemetryStore())
    forced = ladder.policy.model_copy(deep=True)
    for tier in (1, 2):
        forced.tiers[tier].verify = True
    judge = Judge(resources.registry.for_setting("model_verifier"), CACHE_DIR / "judge.jsonl")
    checker = Checker(judge)
    items = [i for i in load_items(dataset) if i.split == "train" and not i.attachments]
    items = items[:limit] if limit else items
    done = {row["key"] for row in load_rows(out)} if out.exists() else set()  # noqa: ASYNC240
    out.parent.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(6)
    written = 0

    async def one(item: Any) -> list[dict[str, Any]]:
        if {f"{item.id}|1", f"{item.id}|2"} <= done:
            return []  # already collected: do not pay for it again
        rows = []
        profile = analyze(item.query)
        context = ladder.context_for(profile)
        shared: dict[str, Any] = {}
        runner = DagRunner(ladder.handlers)
        for tier in (1, 2):
            key = f"{item.id}|{tier}"
            graph = build_attempt_graph(
                tier, profile, forced, settings, context if tier == 1 else None
            )
            ctx = RunContext(query_id=key, query=item.query, shared=dict(shared))
            async with semaphore:
                results = await runner.run(graph, ctx)
            if tier == 1:
                shared = {n: results[n] for n in context if n in results}
            output = results[graph.output_node or graph.nodes[-1].id]
            if key in done or not output.ok:  # duplicates and failed attempts are skipped
                continue
            check = await checker.check(item, output.output)
            rows.append({
                "key": key, "item_id": item.id, "category": item.category, "tier": tier,
                "components": output.data.get("components", {}), "correct": check.correct,
                "answer": output.output,
                "cost_usd": sum(r.cost_usd for r in results.values()),
            })  # fmt: skip
        return rows

    try:
        for batch in await asyncio.gather(*(one(item) for item in items)):
            with out.open("a") as fh:
                for row in batch:
                    fh.write(json.dumps(row, default=str) + "\n")
                    written += 1
    finally:
        await resources.aclose()
    return written


def load_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate confidence weights and thresholds.")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect", help="run attempts on the train split (costs money)")
    c.add_argument("--dataset", type=Path, default=ROOT / "benchmark/datasets/mixed.jsonl")
    c.add_argument("--out", type=Path, default=DEFAULT_ROWS)
    c.add_argument("--limit", type=int, default=None)
    f = sub.add_parser("fit", help="fit weights/thresholds from collected rows (offline)")
    f.add_argument("--rows", type=Path, default=DEFAULT_ROWS)
    f.add_argument("--write", action="store_true", help="write planner/calibration.yaml")
    args = parser.parse_args(argv)
    if args.command == "collect":
        print(
            f"wrote {asyncio.run(collect(args.dataset, args.out, args.limit))} rows to {args.out}"
        )
        return
    from neuroroute.planner.policy import load_policy

    base = load_policy(calibration=False).confidence
    calibration = fit_rows(load_rows(args.rows), base)
    print(yaml.safe_dump(calibration, sort_keys=False))
    if args.write:
        print(f"wrote {write_calibration(calibration)}")


if __name__ == "__main__":
    main()
