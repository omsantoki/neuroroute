"""Learned tier choice: logistic regression on query embeddings + heuristic features.

    uv run python -m neuroroute.analyzer.learned train \\
        --results benchmark/results/<run>.json --dataset benchmark/datasets/mixed.jsonl

Labels are the cheapest tier whose fixed baseline answered correctly (fixed_small=1,
fixed_mid=2, fixed_large=3). Items no tier solved are labelled 1: escalating them only
adds cost. Class weighting and regularization are chosen by cross-validation on the
train split. Only the dataset's train
split is used for fitting; the test split is reported as held-out accuracy.
At runtime the classifier and the heuristic policy rule each suggest a tier; if they
disagree, a cheap LLM call picks one of the two.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import pickle
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from neuroroute.analyzer.heuristics import KEYWORDS, analyze
from neuroroute.executor.adapters.base import AdapterError, CompletionOptions, LLMAdapter
from neuroroute.executor.adapters.embeddings import Embedder, EmbeddingResult
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import NodeKind, NodeResult, QueryProfile, TaskType

TIER_BY_SYSTEM = {"fixed_small": 1, "fixed_mid": 2, "fixed_large": 3}
TASK_TYPES = [t.value for t in TaskType]
TIEBREAK_PROMPT = (
    "Decide how capable a language model must be to answer the user's request correctly. "
    "Tier 1: small fast model (greetings, well-known facts, simple arithmetic, short simple "
    "code). Tier 2: mid-size model (multi-step reasoning, word problems, moderate code). "
    "Tier 3: flagship model (hard proofs, complex or long code, obscure expert knowledge). "
    'Choose only between tier {a} and tier {b}. Reply with JSON only: {{"tier": <number>}}'
)


def heuristic_features(profile: QueryProfile) -> tuple[list[float], list[str]]:
    """Scaled numeric features from the analyzer's profile."""
    f = profile.features
    hits = f.get("keyword_hits", {})
    values: dict[str, float] = {
        "difficulty": profile.difficulty / 5,
        "log_words": math.log1p(f.get("word_count", 0)) / 6,
        "digits": min(f.get("digit_count", 0), 20) / 20,
        "math_symbols": min(f.get("math_symbols", 0), 10) / 10,
        "code_blocks": min(f.get("code_blocks", 0), 3) / 3,
        "sub_questions": min(f.get("sub_questions", 0), 5) / 5,
        "has_equation": float(f.get("has_equation", False)),
        "needs_retrieval": float(profile.needs_retrieval),
        "n_tools": len(profile.needs_tools) / 3,
    }
    for name in KEYWORDS:
        values[f"kw_{name}"] = min(len(hits.get(name, [])), 3) / 3
    for task in TASK_TYPES:
        values[f"task_{task}"] = float(profile.task_type.value == task)
    return list(values.values()), list(values.keys())


def feature_vector(embedding: list[float], profile: QueryProfile) -> np.ndarray:
    numeric, _ = heuristic_features(profile)
    return np.array([*embedding, *numeric], dtype=np.float32)


class LearnedRouter:
    """A fitted classifier plus the metadata needed to use it safely."""

    def __init__(self, model: Any, meta: dict[str, Any]) -> None:
        self.model = model
        self.meta = meta

    @property
    def embedding_model(self) -> str:
        return str(self.meta.get("embedding_model", ""))

    @classmethod
    def load(cls, path: Path | str) -> LearnedRouter | None:
        path = Path(path)
        if not path.exists():
            return None
        with path.open("rb") as fh:
            payload = pickle.load(fh)  # noqa: S301 - our own artifact, written by `train`
        return cls(payload["model"], payload["meta"])

    def save(self, path: Path | str) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as fh:
            pickle.dump({"model": self.model, "meta": self.meta}, fh)

    def predict(
        self, embedding: list[float], profile: QueryProfile
    ) -> tuple[int, dict[int, float]]:
        x = feature_vector(embedding, profile).reshape(1, -1)
        probs = self.model.predict_proba(x)[0]
        by_tier = {int(c): float(p) for c, p in zip(self.model.classes_, probs, strict=True)}
        return max(by_tier, key=by_tier.get), by_tier  # type: ignore[arg-type]


def parse_tier(text: str, allowed: tuple[int, int]) -> int | None:
    try:
        tier = int(json.loads(text[text.index("{") : text.rindex("}") + 1])["tier"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        match = re.search(r"[123]", text)
        tier = int(match.group()) if match else -1
    return tier if tier in allowed else None


class TierSuggester:
    """Combines the learned router, the heuristic rule tier and an LLM tie-break."""

    def __init__(
        self,
        router: LearnedRouter,
        embedder: Embedder,
        tiebreak: LLMAdapter | None = None,
        prices: PriceTable | None = None,
    ) -> None:
        self.router = router
        self.embedder = embedder
        self.tiebreak = tiebreak
        self.prices = prices or default_price_table()

    async def suggest(
        self,
        query: str,
        profile: QueryProfile,
        heuristic_tier: int,
        *,
        embedding: EmbeddingResult | None = None,
        raise_only: bool = False,
    ) -> tuple[int, str, list[NodeResult]]:
        """(tier, source, nodes) where source is "learned", "llm" or "heuristic".

        `embedding` is the query's embedding if it was already computed (by the cache
        lookup) with the same model; it is then not paid for twice. With `raise_only`,
        a learned tier at or below `heuristic_tier` returns the heuristic tier without
        the LLM tie-break (the planner would discard a lower tier anyway).
        """
        nodes: list[NodeResult] = []
        model_ref = self.embedder.model_ref
        reused = embedding is not None and f"{embedding.provider}:{embedding.model}" == model_ref
        embedded = embedding if reused and embedding is not None else None
        if embedded is None:
            embedded = await self.embedder.embed([query])
        learned_tier, probs = self.router.predict(embedded.vectors[0], profile)
        tokens = 0 if reused else embedded.tokens
        nodes.append(NodeResult(
            node_id="router", kind=NodeKind.ROUTER, model=model_ref,
            tokens_in=tokens, latency_ms=0.0 if reused else embedded.latency_ms,
            cost_usd=self.prices.cost(model_ref, tokens, 0).usd,
            output=str(learned_tier),
            data={"learned_tier": learned_tier, "heuristic_tier": heuristic_tier,
                  "probabilities": probs, "embedding_reused": reused},
        ))  # fmt: skip
        if raise_only and learned_tier < heuristic_tier:
            return heuristic_tier, "heuristic", nodes
        if learned_tier == heuristic_tier or self.tiebreak is None:
            return learned_tier, "learned", nodes
        pair = (min(learned_tier, heuristic_tier), max(learned_tier, heuristic_tier))
        chosen, tokens, error = heuristic_tier, (0, 0), None
        try:
            result = await self.tiebreak.complete(
                [{"role": "system", "content": TIEBREAK_PROMPT.format(a=pair[0], b=pair[1])},
                 {"role": "user", "content": query[:4000]}],
                CompletionOptions(reasoning_effort="low", max_output_tokens=1000,
                                  response_format={"type": "json_object"}),
            )  # fmt: skip
            tokens = (result.tokens_in, result.tokens_out)
            parsed = parse_tier(result.text, pair)
            if parsed is not None:
                chosen = parsed
            else:
                error = "unreadable tie-break; using heuristic tier"
        except AdapterError as exc:
            error = f"tie-break failed: {exc}; using heuristic tier"
        model = self.tiebreak.model_ref
        nodes.append(NodeResult(
            node_id="router_tiebreak", kind=NodeKind.ROUTER, model=model, output=str(chosen),
            tokens_in=tokens[0], tokens_out=tokens[1],
            cost_usd=self.prices.cost(model, tokens[0], tokens[1]).usd,
            data={"candidates": list(pair), "chosen": chosen, "note": error},
        ))  # fmt: skip
        return chosen, "llm", nodes


# -- training ---------------------------------------------------------------


def cheapest_correct_tiers(results: dict[str, Any], unsolved: int = 1) -> dict[str, int]:
    """item_id -> cheapest tier whose fixed baseline was correct (`unsolved` if none was)."""
    correct: dict[str, dict[int, bool]] = {}
    for row in results["records"]:
        tier = TIER_BY_SYSTEM.get(row["system"])
        if tier is None or row.get("status") == "skipped":
            continue
        correct.setdefault(row["item_id"], {})[tier] = bool(row["correct"])
    labels = {}
    for item_id, by_tier in correct.items():
        if len(by_tier) < len(TIER_BY_SYSTEM):
            continue
        labels[item_id] = next((t for t in (1, 2, 3) if by_tier.get(t)), unsolved)
    return labels


GRID = [{"c": c, "class_weight": w} for c in (0.1, 1.0, 10.0) for w in (None, "balanced")]


def new_classifier(c: float = 1.0, class_weight: str | None = "balanced") -> Any:
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(C=c, class_weight=class_weight, max_iter=5000)


def fit(
    x: np.ndarray, y: np.ndarray, *, c: float = 1.0, class_weight: str | None = "balanced"
) -> Any:
    return new_classifier(c, class_weight).fit(x, y)


class CachingEmbedder(Embedder):
    """Wraps an embedder with a JSON file cache keyed by text (training re-runs are free)."""

    def __init__(self, inner: Embedder, path: Path) -> None:
        super().__init__(inner.model, timeout_s=inner.timeout_s)
        self.provider = inner.provider
        self.inner = inner
        self.path = path
        self.cache: dict[str, list[float]] = json.loads(path.read_text()) if path.exists() else {}

    def _key(self, text: str) -> str:
        return f"{self.inner.model_ref}|{text}"

    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        missing = [t for t in dict.fromkeys(texts) if self._key(t) not in self.cache]
        tokens = 0
        if missing:
            result = await self.inner.embed(missing)
            tokens = result.tokens
            for text, vector in zip(missing, result.vectors, strict=True):
                self.cache[self._key(text)] = vector
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.cache))
        return [self.cache[self._key(t)] for t in texts], tokens


async def train(
    results: dict[str, Any],
    items: list[dict[str, Any]],
    embedder: Embedder,
    out_path: Path,
    *,
    grid: list[dict[str, Any]] | None = None,
    results_name: str = "",
    extra: list[tuple[str, int]] | None = None,
    baseline: LearnedRouter | None = None,
) -> dict[str, Any]:
    """Fit on the train split of `items` with labels from a benchmark `results` dict.

    The hyper-parameters come from `grid`, picked by cross-validated accuracy on the
    train split only; the test split is scored once, at the end.

    `extra` adds labelled queries (e.g. from user feedback) to the train split. A label
    for a train item's query replaces its benchmark label; one for a test item's query
    is ignored, so the held-out set stays untouched. `baseline` (the current model) is
    scored on the same test split for comparison.
    """
    from sklearn.model_selection import cross_val_predict

    labels = cheapest_correct_tiers(results)
    items = [i for i in items if i["id"] in labels and not i.get("placeholder")]
    by_query = {i["query"]: i for i in items}
    extra_used = 0
    for index, (query, label) in enumerate(extra or []):
        item = by_query.get(query)
        if item is None:
            item = {"id": f"feedback-{index}", "query": query, "split": "train"}
            items.append(item)
            by_query[query] = item
        elif item.get("split", "train") != "train":
            continue
        labels[item["id"]] = int(label)
        extra_used += 1
    if not any(i.get("split", "train") == "train" for i in items):
        raise ValueError(
            "no labelled train-split items: the results file covers only the test split. "
            "Train from a run that includes the train split (run_eval without --split) "
            "or add feedback labels."
        )
    vectors: list[list[float]] = []
    for start in range(0, len(items), 64):
        batch = items[start : start + 64]
        vectors.extend((await embedder.embed([i["query"] for i in batch])).vectors)
    x = np.stack(
        [feature_vector(v, analyze(i["query"])) for v, i in zip(vectors, items, strict=True)]
    )
    y = np.array([labels[i["id"]] for i in items])
    train_mask = np.array([i.get("split", "train") == "train" for i in items])
    x_train, y_train = x[train_mask], y[train_mask]
    folds = min(5, min(Counter(y_train.tolist()).values()))
    candidates = grid or [{"c": 1.0, "class_weight": "balanced"}]
    scored = []
    for params in candidates:
        if folds >= 2:
            pred = cross_val_predict(new_classifier(**params), x_train, y_train, cv=folds)
            scored.append((float((pred == y_train).mean()), params))
        else:
            scored.append((float("nan"), params))
    cv_accuracy, chosen = max(scored, key=lambda s: (s[0], s[1]["class_weight"] is None))
    model = fit(x_train, y_train, **chosen)
    test_accuracy = baseline_accuracy = None
    if (~train_mask).any():
        test_accuracy = float((model.predict(x[~train_mask]) == y[~train_mask]).mean())
        if baseline is not None and baseline.embedding_model == embedder.model_ref:
            try:
                predicted = baseline.model.predict(x[~train_mask])
                baseline_accuracy = float((predicted == y[~train_mask]).mean())
            except ValueError:  # trained with other features
                baseline_accuracy = None
    meta = {
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "results_file": results_name,
        "embedding_model": embedder.model_ref,
        "feature_names": heuristic_features(QueryProfile(difficulty=1))[1],
        "train_size": int(train_mask.sum()),
        "test_size": int((~train_mask).sum()),
        "label_counts_train": dict(Counter(y[train_mask].tolist())),
        "params": chosen,
        "cv_accuracy": None if math.isnan(cv_accuracy) else cv_accuracy,
        "cv_grid": [{"cv_accuracy": a, **p} for a, p in scored],
        "train_always_tier1_accuracy": float((y_train == 1).mean()),
        "test_accuracy": test_accuracy,
        "baseline_test_accuracy": baseline_accuracy,
        "feedback_labels": extra_used,
        "always_tier1_test_accuracy": float((y[~train_mask] == 1).mean())
        if (~train_mask).any()
        else None,
    }
    LearnedRouter(model, meta).save(out_path)
    return meta


async def _train_cli(args: argparse.Namespace) -> None:
    from neuroroute.config import get_settings
    from neuroroute.executor.adapters.registry import AdapterRegistry

    settings = get_settings()
    registry = AdapterRegistry(settings)
    base_embedder = registry.embedder()
    if base_embedder is None:
        raise SystemExit("EMBEDDING_MODEL is not set")
    embedder = CachingEmbedder(base_embedder, args.embedding_cache)
    out = Path(args.out or settings.router_model_path)
    results = json.loads(args.results.read_text())  # noqa: ASYNC240 - one-off CLI read
    items = [json.loads(x) for x in args.dataset.read_text().splitlines() if x]  # noqa: ASYNC240
    try:
        meta = await train(results, items, embedder, out, grid=GRID, results_name=args.results.name)
    finally:
        await registry.aclose()
    print(json.dumps(meta, indent=2, default=str))
    print(f"saved {out}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train the learned tier router.")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("train")
    cmd.add_argument("--results", type=Path, required=True)
    cmd.add_argument("--dataset", type=Path, default=Path("benchmark/datasets/mixed.jsonl"))
    cmd.add_argument("--out", type=Path, default=None)
    cmd.add_argument(
        "--embedding-cache", type=Path, default=Path("benchmark/cache/router_embeddings.json")
    )
    args = parser.parse_args(argv)
    asyncio.run(_train_cli(args))


if __name__ == "__main__":
    main()
