"""Retrain the learned tier router from benchmark labels plus user feedback.

    uv run python scripts/retrain_router.py                         # latest results + API feedback
    uv run python scripts/retrain_router.py --feedback-file labels.json
    uv run python scripts/retrain_router.py --no-feedback --force

Feedback labels (from `GET /feedback`): correct at tier k gives k; wrong at tier k < 3
gives k+1; wrong at tier 3 gives 1, the benchmark's convention for queries no tier
solves. Labels without a tier (cache hits) are skipped. Feedback joins the train split
only, so the held-out accuracy stays comparable between models.

The new model is written next to the current one as `<name>.candidate.pkl` and replaces
it only if its held-out accuracy is at least the current model's (or with --force).
Restart the API afterwards: it loads the router model at start-up.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # `python scripts/retrain_router.py` puts only scripts/ on the path
    sys.path.insert(0, str(ROOT))

from neuroroute.analyzer.learned import GRID, CachingEmbedder, LearnedRouter, train  # noqa: E402
from neuroroute.executor.adapters.embeddings import Embedder  # noqa: E402

RESULTS_DIR = ROOT / "benchmark" / "results"
DATASET = ROOT / "benchmark" / "datasets" / "mixed.jsonl"
RESULT_NAME = re.compile(r"^\d{8}T\d{6}Z\.json$")


def tier_label(tier: int, correct: bool) -> int:
    """Correct at tier k: k. Wrong: one tier up, or 1 when even tier 3 failed."""
    if correct:
        return tier
    return tier + 1 if tier < 3 else 1


def feedback_labels(rows: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """(query, tier label) per labelled query; for repeated query text the newest wins.

    `rows` are newest first, as `GET /feedback` returns them.
    """
    labels: dict[str, int] = {}
    for row in reversed(rows):
        tier = row.get("tier")
        if tier is None or not str(row.get("query", "")).strip():
            continue
        labels[row["query"]] = tier_label(int(tier), bool(row["correct"]))
    return list(labels.items())


def latest_results(results_dir: Path = RESULTS_DIR) -> Path:
    files = sorted(p for p in results_dir.glob("*.json") if RESULT_NAME.match(p.name))
    if not files:
        raise SystemExit(f"no benchmark results in {results_dir}; run benchmark.run_eval first")
    return files[-1]


def fetch_feedback(api_url: str, limit: int = 1000) -> list[dict[str, Any]]:
    import httpx

    from neuroroute.api.auth import client_headers

    try:
        response = httpx.get(
            f"{api_url.rstrip('/')}/feedback", params={"limit": limit}, timeout=30,
            headers=client_headers(),
        )  # fmt: skip
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise SystemExit(
            f"could not read feedback from {api_url} ({exc}); use --feedback-file or --no-feedback"
        ) from exc
    return response.json()["labels"]


def decide(meta: dict[str, Any], has_current: bool, force: bool) -> tuple[bool, str]:
    """Whether the candidate replaces the current model, and why."""
    new, old = meta.get("test_accuracy"), meta.get("baseline_test_accuracy")
    if force:
        return True, "replaced (--force)"
    if not has_current:
        return True, "no current model; saved the new one"
    if new is None:
        return False, "no held-out items to compare on; use --force to replace"
    if old is None:
        return False, (
            "the current model could not be scored on the held-out split (different "
            "embedding model or features); use --force to replace it"
        )
    if new >= old:
        return True, f"held-out accuracy {new:.3f} >= current {old:.3f}; replaced"
    return False, f"held-out accuracy {new:.3f} < current {old:.3f}; kept the current model"


async def retrain(
    results: dict[str, Any],
    items: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    embedder: Embedder,
    out: Path,
    *,
    force: bool = False,
    results_name: str = "",
    grid: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], bool, str]:
    current = LearnedRouter.load(out)
    candidate = out.with_name(f"{out.stem}.candidate{out.suffix}")
    meta = await train(
        results, items, embedder, candidate, grid=grid or GRID, results_name=results_name,
        extra=feedback_labels(rows), baseline=current,
    )  # fmt: skip
    replace, reason = decide(meta, current is not None, force)
    if replace:
        candidate.replace(out)
    return meta, replace, reason


async def _main(args: argparse.Namespace) -> None:
    from neuroroute.config import get_settings
    from neuroroute.executor.adapters.registry import AdapterRegistry

    if args.no_feedback:
        rows: list[dict[str, Any]] = []
    elif args.feedback_file:
        rows = json.loads(args.feedback_file.read_text())  # noqa: ASYNC240 - one-off CLI read
        rows = rows["labels"] if isinstance(rows, dict) else rows
    else:
        rows = fetch_feedback(args.api_url)
    results_path = args.results or latest_results()
    results = json.loads(results_path.read_text())  # noqa: ASYNC240
    items = [json.loads(x) for x in args.dataset.read_text().splitlines() if x]  # noqa: ASYNC240

    settings = get_settings()
    registry = AdapterRegistry(settings)
    base = registry.embedder()
    if base is None:
        raise SystemExit("EMBEDDING_MODEL is not set")
    out = Path(args.out or settings.router_model_path)
    try:
        meta, replaced, reason = await retrain(
            results, items, rows, CachingEmbedder(base, args.embedding_cache), out,
            force=args.force, results_name=results_path.name,
        )  # fmt: skip
    finally:
        await registry.aclose()
    summary = {k: meta.get(k) for k in (
        "results_file", "train_size", "test_size", "feedback_labels", "label_counts_train",
        "params", "cv_accuracy", "test_accuracy", "baseline_test_accuracy",
    )}  # fmt: skip
    print(json.dumps(summary, indent=2, default=str))
    print(f"{reason}: {out if replaced else out.with_name(f'{out.stem}.candidate{out.suffix}')}")
    if replaced:
        print("Restart the API to load the new router model.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Retrain the learned router with feedback.")
    parser.add_argument("--results", type=Path, default=None, help="default: newest results file")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument(
        "--api-url", default=os.environ.get("NEUROROUTE_API_URL") or "http://localhost:8000"
    )
    parser.add_argument(
        "--feedback-file", type=Path, default=None, help="JSON list or GET /feedback body"
    )
    parser.add_argument("--no-feedback", action="store_true", help="benchmark labels only")
    parser.add_argument("--out", type=Path, default=None, help="default: ROUTER_MODEL_PATH")
    parser.add_argument(
        "--embedding-cache", type=Path, default=ROOT / "benchmark/cache/router_embeddings.json"
    )
    parser.add_argument("--force", action="store_true", help="replace even if accuracy drops")
    asyncio.run(_main(parser.parse_args(argv)))


if __name__ == "__main__":
    main()
