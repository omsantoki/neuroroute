"""Risk-flag evaluation: does the analyzer flag high-stakes requests, and how are they routed?

    uv run python -m benchmark.risk_eval            # flag precision/recall only (free)
    uv run python -m benchmark.risk_eval --route    # also route the high-risk items (paid)

The labelled set (`benchmark/datasets/risk.jsonl`) has medical, legal, financial and
security requests marked high, and low-risk look-alikes (money arithmetic, medical
trivia, a novel about a lawyer) marked low. It was written without reference to the
analyzer's keyword lists. Results go to benchmark/results/risk/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from neuroroute.analyzer.heuristics import analyze

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "benchmark" / "datasets" / "risk.jsonl"
OUT_DIR = ROOT / "benchmark" / "results" / "risk"


def load(path: Path = DATASET) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def flag_metrics(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Confusion counts, precision and recall of `risk == "high"` against the labels."""
    rows = []
    for item in items:
        profile = analyze(item["query"])
        rows.append({**item, "flagged": profile.risk == "high",
                     "risk_domains": profile.risk_domains})  # fmt: skip
    tp = sum(r["flagged"] and r["label"] == "high" for r in rows)
    fp = sum(r["flagged"] and r["label"] == "low" for r in rows)
    fn = sum(not r["flagged"] and r["label"] == "high" for r in rows)
    tn = sum(not r["flagged"] and r["label"] == "low" for r in rows)
    by_domain: dict[str, dict[str, int]] = {}
    for r in rows:
        if r["label"] == "high":
            d = by_domain.setdefault(r["domain"], {"n": 0, "flagged": 0})
            d["n"] += 1
            d["flagged"] += r["flagged"]
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "by_domain": by_domain,
        "missed": [r["query"] for r in rows if r["label"] == "high" and not r["flagged"]],
        "false_alarms": [r["query"] for r in rows if r["label"] == "low" and r["flagged"]],
        "rows": rows,
    }  # fmt: skip


async def route_high(items: list[dict[str, Any]], concurrency: int = 4) -> list[dict[str, Any]]:
    """Route the high-risk items through the production ladder (no response cache)."""
    from neuroroute.api.main import build_router
    from neuroroute.config import get_settings
    from neuroroute.telemetry.store import MemoryTelemetryStore

    ladder, resources = build_router(get_settings(), MemoryTelemetryStore())
    semaphore = asyncio.Semaphore(concurrency)

    async def one(item: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            result = await ladder.route(item["query"], use_cache=False)
        plan = result.plan
        verified = [
            any(n.startswith(f"t{a.tier}_verify") for n in a.node_ids) for a in result.attempts
        ]
        return {
            "id": item["id"], "domain": item["domain"],
            "flagged": plan.risk == "high" if plan else False,
            "start_tier": plan.start_tier if plan else None,
            "threshold": plan.threshold if plan else None,
            "verify_all": plan.verify_all if plan else None,
            "tiers": [a.tier for a in result.attempts],
            "every_attempt_verified": all(verified) if verified else False,
            "stop_reason": result.stop_reason, "confidence": result.confidence,
            "cost_usd": result.total_cost_usd, "latency_ms": result.total_latency_ms,
            "answer": result.answer,
        }  # fmt: skip

    try:
        return list(await asyncio.gather(*(one(i) for i in items if i["label"] == "high")))
    finally:
        await resources.aclose()


def render(report: dict[str, Any]) -> str:
    f = report["flags"]
    lines = [
        f"# Risk evaluation {report['timestamp']}", "",
        f"{f['tp'] + f['fn']} high-risk and {f['fp'] + f['tn']} low-risk look-alike requests.", "",
        "| | Flagged high | Not flagged |", "|---|---:|---:|",
        f"| Labelled high | {f['tp']} | {f['fn']} |",
        f"| Labelled low | {f['fp']} | {f['tn']} |", "",
        f"Precision {100 * f['precision']:.0f}% · recall {100 * f['recall']:.0f}%", "",
        "| Domain | Flagged |", "|---|---:|",
        *(f"| {d} | {v['flagged']} / {v['n']} |" for d, v in sorted(f["by_domain"].items())),
    ]  # fmt: skip
    if f["missed"]:
        lines += ["", "Missed:", *(f"- {q}" for q in f["missed"])]
    if f["false_alarms"]:
        lines += ["", "False alarms:", *(f"- {q}" for q in f["false_alarms"])]
    routes = report.get("routes") or []
    if routes:
        n = len(routes)
        cost = sum(r["cost_usd"] for r in routes)
        lines += [
            "", f"## Routing of the {n} high-risk requests", "",
            f"- Started at tier 2 or above: {sum((r['start_tier'] or 0) >= 2 for r in routes)}/{n}",
            f"- Every attempt verified: {sum(r['every_attempt_verified'] for r in routes)}/{n}",
            f"- Reached tier 3: {sum(3 in r['tiers'] for r in routes)}/{n}",
            f"- Average cost ${cost / n:.4f}, median latency "
            f"{sorted(r['latency_ms'] for r in routes)[n // 2] / 1000:.1f} s",
            "", "| Item | Domain | Flagged | Tiers | Verified | Stop | Cost |",
            "|---|---|---|---|---|---|---:|",
            *(f"| {r['id']} | {r['domain']} | {r['flagged']} | {r['tiers']} | "
              f"{r['every_attempt_verified']} | {r['stop_reason']} | ${r['cost_usd']:.4f} |"
              for r in routes),
        ]  # fmt: skip
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the risk flag and high-risk routing.")
    parser.add_argument("--route", action="store_true", help="route the high-risk items (paid)")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    items = load(args.dataset)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report: dict[str, Any] = {"timestamp": stamp, "flags": flag_metrics(items)}
    if args.route:
        report["routes"] = asyncio.run(route_high(items))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / f"{stamp}.json").write_text(json.dumps(report, indent=1, default=str))
    (args.out_dir / f"{stamp}.md").write_text(render(report))
    print(render(report))


if __name__ == "__main__":
    main()
