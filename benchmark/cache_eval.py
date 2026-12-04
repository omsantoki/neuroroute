"""Semantic cache evaluation: does a paraphrase reuse the stored answer, and does a
near-miss ("18% of 240" after "15% of 240") correctly route again?

    uv run python -m benchmark.cache_eval          # about $0.0001 of embeddings

Each labelled pair (`benchmark/datasets/cache_pairs.jsonl`) gets its own empty cache:
the first query's answer is stored, the second query is looked up. Results go to
benchmark/results/cache/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from neuroroute.cache.semantic import MemoryCacheBackend, SemanticCache
from neuroroute.types import RouteResult

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "benchmark" / "datasets" / "cache_pairs.jsonl"
OUT_DIR = ROOT / "benchmark" / "results" / "cache"


def _cosine(a: list[float] | None, b: list[float] | None) -> float | None:
    if not a or not b:
        return None
    va, vb = np.asarray(a), np.asarray(b)
    return float(va @ vb / (np.linalg.norm(va) * np.linalg.norm(vb)))


async def evaluate(pairs: list[dict[str, Any]], embedder: Any, threshold: float) -> list[dict]:
    rows = []
    for pair in pairs:
        cache = SemanticCache(MemoryCacheBackend(), embedder, threshold=threshold)
        first = await cache.lookup(pair["first"], "balanced")
        stored = RouteResult(answer=f"answer to: {pair['first']}", confidence=0.95,
                             stop_reason="confident", mode="balanced")  # fmt: skip
        await cache.store(pair["first"], "balanced", stored, first.vector)
        second = await cache.lookup(pair["second"], "balanced")
        hit = second.hit is not None
        rows.append({
            **pair, "hit": hit, "exact": bool(second.hit and second.hit.exact),
            "similarity": _cosine(first.vector, second.vector),
            "outcome": ("correct hit" if hit else "missed paraphrase") if pair["should_hit"]
            else ("wrong hit" if hit else "correct miss"),
        })  # fmt: skip
    return rows


def summary(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    same = [r for r in rows if r["should_hit"]]
    diff = [r for r in rows if not r["should_hit"]]
    return {
        "threshold": threshold,
        "paraphrases": len(same), "reused": sum(r["hit"] for r in same),
        "near_misses": len(diff), "wrong_hits": sum(r["hit"] for r in diff),
    }  # fmt: skip


def render(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# Semantic cache evaluation {report['timestamp']}", "",
        f"Similarity threshold {s['threshold']}; one empty cache per pair.", "",
        f"- Paraphrases answered from the cache: {s['reused']} / {s['paraphrases']}",
        f"- Near-misses wrongly answered from the cache: {s['wrong_hits']} / {s['near_misses']}",
        "", "| Pair | First | Second | Similarity | Outcome |", "|---|---|---|---:|---|",
    ]  # fmt: skip
    for r in report["rows"]:
        sim = f"{r['similarity']:.3f}" if r["similarity"] is not None else "-"
        lines.append(f"| {r['id']} | {r['first']} | {r['second']} | {sim} | {r['outcome']} |")
    return "\n".join(lines) + "\n"


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    from neuroroute.config import get_settings
    from neuroroute.executor.adapters.registry import AdapterRegistry

    settings = get_settings()
    registry = AdapterRegistry(settings)
    embedder = registry.embedder()
    if embedder is None:
        raise SystemExit("the cache evaluation needs EMBEDDING_MODEL")
    pairs = [json.loads(line) for line in args.dataset.read_text().splitlines() if line.strip()]
    threshold = args.threshold or settings.cache_similarity_threshold
    try:
        rows = await evaluate(pairs, embedder, threshold)
    finally:
        await registry.aclose()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return {"timestamp": stamp, "summary": summary(rows, threshold), "rows": rows}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the semantic cache on labelled pairs.")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    report = asyncio.run(main_async(args))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = report["timestamp"]
    (args.out_dir / f"{stamp}.json").write_text(json.dumps(report, indent=1, default=str))
    (args.out_dir / f"{stamp}.md").write_text(render(report))
    print(render(report))


if __name__ == "__main__":
    main()
