"""Run NeuroRoute and the fixed baselines over the benchmark and write a report.

    uv run python -m benchmark.run_eval --limit 20                     # pilot
    uv run python -m benchmark.run_eval                                # full run
    uv run python -m benchmark.run_eval --cached                       # replay from cache only
    uv run python -m benchmark.run_eval --systems neuroroute,fixed_large --modes cheap,balanced
    uv run python -m benchmark.run_eval --refresh neuroroute_cheap,neuroroute,neuroroute_best

Responses are cached in benchmark/cache/ so a re-run only pays for new answers. The cache
key holds a system's config, not its code: after a code change, `--refresh` the changed
systems so they answer again while unchanged baselines replay for free.
Results go to benchmark/results/<timestamp>.json, .md and plot HTML files.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmark.checkers import Checker, Judge
from benchmark.datasets.build import DEFAULT_OUT, load_items
from benchmark.metrics import analysis, comparison, compute_metrics
from benchmark.schema import BenchItem, ItemResult, SystemAnswer
from benchmark.systems import (
    ALL_SYSTEMS,
    CACHE_DIR,
    VARIANTS,
    System,
    build_systems,
    config_hash,
)

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "benchmark" / "results"


class CacheMiss(RuntimeError):
    """Cached-only mode found no stored answer."""


class ResponseCache:
    """JSONL store of system answers keyed by system, config hash and item id."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._rows: dict[str, SystemAnswer] = {}
        if path and path.exists():
            for line in path.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._rows[row["key"]] = SystemAnswer.model_validate(row["answer"])

    @staticmethod
    def key(system: str, config: str, item_id: str, tag: str = "") -> str:
        """`tag` covers per-item inputs that are not part of the system config."""
        return f"{system}|{config}|{item_id}" + (f"|{tag}" if tag else "")

    def get(self, key: str) -> SystemAnswer | None:
        return self._rows.get(key)

    def put(self, key: str, answer: SystemAnswer) -> None:
        self._rows[key] = answer
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as fh:
                fh.write(json.dumps({"key": key, "answer": answer.model_dump()}) + "\n")


async def evaluate(
    items: list[BenchItem],
    systems: list[System],
    checker: Checker,
    cache: ResponseCache,
    *,
    concurrency: int = 8,
    cached_only: bool = False,
    progress: bool = False,
    refresh: set[str] | None = None,
) -> list[ItemResult]:
    """Answer and check every (system, item) pair under one concurrency limit.

    Systems named in `refresh` ignore cached answers (new answers are still cached).
    """
    refresh = refresh or set()
    semaphore = asyncio.Semaphore(concurrency)
    hashes = {s.name: config_hash(s.config()) for s in systems}
    done = 0
    total = sum(not i.placeholder for i in items) * len(systems)

    async def one(system: System, item: BenchItem) -> ItemResult:
        nonlocal done
        base = {"system": system.name, "item_id": item.id, "category": item.category,
                "split": item.split}  # fmt: skip
        if item.placeholder:
            return ItemResult(**base, status="skipped", check_detail="placeholder")
        tag_fn = getattr(system, "cache_tag", None)
        key = ResponseCache.key(
            system.name, hashes[system.name], item.id, tag_fn(item) if tag_fn else ""
        )
        answer = None if system.name in refresh else cache.get(key)
        cached = answer is not None
        if answer is None:
            if cached_only:
                raise CacheMiss(f"no cached answer for {key}")
            async with semaphore:
                try:
                    answer = await system.answer(item)
                except Exception as exc:  # one failure must not stop the run
                    answer = SystemAnswer(error=f"{type(exc).__name__}: {exc}"[:300])
            if answer.error is None:
                cache.put(key, answer)
        async with semaphore:
            check = await checker.check(item, answer.answer)
        done += 1
        if progress and (done % 25 == 0 or done == total):
            print(f"  {done}/{total} answered", file=sys.stderr, flush=True)
        return ItemResult(
            **base, **answer.model_dump(), status="error" if answer.error else "ok",
            correct=check.correct and answer.error is None, check_detail=check.detail,
            cached=cached,
        )  # fmt: skip

    tasks = [one(system, item) for system in systems for item in items]
    return list(await asyncio.gather(*tasks))


def select_items(
    items: list[BenchItem],
    limit: int | None = None,
    categories: list[str] | None = None,
    split: str | None = None,
) -> list[BenchItem]:
    """Filter by split and category, then keep the first `limit` (the file is pre-shuffled)."""
    if split:
        items = [i for i in items if i.split == split]
    if categories:
        items = [i for i in items if i.category in categories]
    return items[:limit] if limit else items


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True, cwd=ROOT, check=True)  # fmt: skip
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def build_report(
    records: list[ItemResult],
    systems: list[System],
    meta: dict[str, Any],
    difficulty: dict[str, int] | None = None,
) -> dict[str, Any]:
    metrics = compute_metrics(records)
    by_split = {
        split: compute_metrics([r for r in records if r.split == split])
        for split in sorted({r.split for r in records})
    }
    names = [s.name for s in systems]
    headline = {
        f"{sys_name}_vs_{base}": comparison(metrics, sys_name, base)
        for sys_name in names if sys_name.startswith("neuroroute")
        for base in ("fixed_large", "fixed_large_full") if base in names
    }  # fmt: skip
    return {
        "meta": {**meta, "systems": {s.name: {"config_hash": config_hash(s.config()),
                                              "config": s.config()} for s in systems}},
        "metrics": metrics,
        "metrics_by_split": by_split,
        "headline": headline,
        "analysis": analysis(records, metrics, difficulty),
        "records": [r.model_dump() for r in records],
    }  # fmt: skip


def _fmt_cost(value: float) -> str:
    return f"${value:.5f}" if value < 0.01 else f"${value:.4f}"


def _summary_table(metrics: dict[str, Any]) -> list[str]:
    lines = [
        "| System | Accuracy | Avg cost / query | Total cost | p50 latency | p95 latency "
        "| Escalated | Errors |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, m in metrics.items():
        o = m["overall"]
        lines.append(
            f"| {name} | {100 * o['accuracy']:.1f}% | {_fmt_cost(o['avg_cost_usd'])} | "
            f"{_fmt_cost(o['total_cost_usd'])} | {o['p50_latency_ms'] / 1000:.2f}s | "
            f"{o['p95_latency_ms'] / 1000:.2f}s | {o['escalated_pct']:.0f}% | {o['errors']} |"
        )
    return lines


def _analysis_lines(an: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    perfect = an.get("oracle")
    if perfect:
        lines += ["", "## Perfect router", "",
                  "Cheapest fixed tier that answered each item correctly: "
                  f"{100 * perfect['accuracy']:.1f}% at {_fmt_cost(perfect['avg_cost_usd'])} "
                  "per query."]  # fmt: skip
        for name, pct in (an.get("saving_captured_pct") or {}).items():
            if pct is not None:
                lines.append(f"- **{name}** captures {pct:.0f}% of its saving against fixed_large.")
    for name, buckets in (an.get("calibration") or {}).items():
        if not buckets:
            continue
        lines += ["", f"## Confidence vs correctness: {name}", "",
                  "| Confidence | Answers | Correct |", "|---|---:|---:|"]  # fmt: skip
        for b in buckets:
            lines.append(
                f"| {b['low']:.1f}-{b['high']:.1f} | {b['n']} | {100 * b['accuracy']:.0f}% |"
            )
    diff = an.get("by_difficulty") or {}
    if diff:
        systems = list(diff)
        lines += ["", "## Accuracy and p50 latency by analyzer difficulty", "",
                  "| Difficulty | " + " | ".join(systems) + " |",
                  "|---|" + "---:|" * len(systems)]  # fmt: skip
        levels = sorted({int(d) for groups in diff.values() for d in groups})
        for level in levels:
            cells = []
            for s in systems:
                g = diff[s].get(level) or diff[s].get(str(level))
                cells.append(
                    f"{100 * g['accuracy']:.0f}% · {g['p50_latency_ms'] / 1000:.1f}s (n={g['n']})"
                    if g and g["n"] else "-"
                )  # fmt: skip
            lines.append(f"| {level} | " + " | ".join(cells) + " |")
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    meta, metrics = report["meta"], report["metrics"]
    lines = [
        f"# Benchmark results {meta['timestamp']}",
        "",
        f"Items: {meta['items']} ({meta['skipped_placeholders']} placeholders skipped) · "
        f"commit `{meta.get('commit') or 'n/a'}` · judge cost {_fmt_cost(meta['judge_cost_usd'])} "
        "(not included below)",
        "",
        *_summary_table(metrics),
    ]
    test = report.get("metrics_by_split", {}).get("test")
    if test:
        n = next(iter(test.values()))["overall"]["n"]
        lines += ["", f"## Held-out test split (n={n})", "",
                  "The learned router and the confidence calibration never saw these items.",
                  "", *_summary_table(test)]  # fmt: skip
    categories = sorted({c for m in metrics.values() for c in m["by_category"]})
    lines += ["", "## Accuracy by category", "",
              "| Category | " + " | ".join(metrics) + " |",
              "|---|" + "---:|" * len(metrics)]  # fmt: skip
    for cat in categories:
        cells = []
        for m in metrics.values():
            c = m["by_category"].get(cat)
            cells.append(f"{100 * c['accuracy']:.0f}% (n={c['n']})" if c and c["n"] else "-")
        lines.append(f"| {cat} | " + " | ".join(cells) + " |")
    lines += _analysis_lines(report.get("analysis") or {})
    headline = {k: v for k, v in report["headline"].items() if v}
    if headline:
        lines += ["", "## NeuroRoute vs fixed pipelines", ""]
        for name, h in headline.items():
            lines.append(
                f"- **{name.replace('_vs_', ' vs ')}**: {h['cost_saving_pct']:.1f}% lower cost per "
                f"query, {h['accuracy_delta_pts']:+.1f} accuracy points, p50 latency "
                f"{h['p50_latency_change_pct']:+.1f}%"
            )
    return "\n".join(lines) + "\n"


def write_report(report: dict[str, Any], out_dir: Path, stamp: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stamp}.json"
    md_path = out_dir / f"{stamp}.md"
    json_path.write_text(json.dumps(report, indent=1, default=str))
    md_path.write_text(render_markdown(report))
    return json_path, md_path


async def main_async(args: argparse.Namespace) -> Path:
    from neuroroute.config import get_settings

    settings = get_settings()
    items = select_items(load_items(args.dataset), args.limit, args.categories, args.split)
    names = list(dict.fromkeys(args.systems))
    systems, registry = build_systems(names, settings, args.modes, args.variants, args.thresholds)
    judge = Judge(
        registry.for_setting("model_verifier"),
        None if args.no_cache else CACHE_DIR / "judge.jsonl",
    )
    cache = ResponseCache(None if args.no_cache else CACHE_DIR / "responses.jsonl")
    print(f"evaluating {len(items)} items x {len(systems)} systems "
          f"({', '.join(s.name for s in systems)})", file=sys.stderr)  # fmt: skip
    started = time.perf_counter()
    try:
        records = await evaluate(
            items, systems, Checker(judge), cache,
            concurrency=args.concurrency, cached_only=args.cached, progress=True,
            refresh=set(args.refresh),
        )  # fmt: skip
    finally:
        await registry.aclose()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    meta = {
        "timestamp": stamp,
        "commit": _git_commit(),
        "dataset": Path(args.dataset).name,
        "items": len(items),
        "skipped_placeholders": sum(i.placeholder for i in items),
        "limit": args.limit,
        "categories": args.categories,
        "split": args.split,
        "concurrency": args.concurrency,
        "wall_time_s": round(time.perf_counter() - started, 1),
        "judge_model": judge.adapter.model_ref,
        "judge_calls": judge.calls,
        "judge_cost_usd": judge.cost_usd,
        "refreshed": list(args.refresh),
        "replayed_answers": {
            s.name: sum(r.cached for r in records if r.system == s.name) for s in systems
        },
    }
    from neuroroute.analyzer.heuristics import analyze

    difficulty = {item.id: analyze(item.query).difficulty for item in items}
    report = build_report(records, systems, meta, difficulty)
    json_path, md_path = write_report(report, args.out_dir, stamp)
    if not args.no_plots:
        from benchmark.plots import write_plots

        write_plots(report, args.out_dir, stamp)
    print(render_markdown(report))
    print(f"saved {json_path} and {md_path}", file=sys.stderr)
    return json_path


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the NeuroRoute benchmark.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--systems", type=_csv, default=list(ALL_SYSTEMS))
    parser.add_argument("--modes", type=_csv, default=["balanced"],
                        help="NeuroRoute modes to run (cheap,balanced,best)")  # fmt: skip
    parser.add_argument("--variants", type=_csv, default=[],
                        help="NeuroRoute ablations: " + ",".join(VARIANTS))  # fmt: skip
    parser.add_argument("--thresholds", type=lambda v: [float(x) for x in _csv(v)], default=[],
                        help="extra NeuroRoute confidence bars, e.g. 0.5,0.7")  # fmt: skip
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--categories", type=_csv, default=None)
    parser.add_argument("--split", choices=["train", "test"], default=None)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--cached", action="store_true", help="replay from cache only")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument(
        "--refresh", type=_csv, default=[], help="systems that answer again, not from cache"
    )
    parser.add_argument("--no-plots", action="store_true")
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    args = parser.parse_args(argv)
    bad_modes = set(args.modes) - {"cheap", "balanced", "best"}
    if bad_modes:
        parser.error(f"unknown modes: {sorted(bad_modes)}")
    return args


def main(argv: list[str] | None = None) -> None:
    asyncio.run(main_async(parse_args(argv)))


if __name__ == "__main__":
    main()
