"""Build benchmark/datasets/mixed.jsonl from pinned public datasets and hand-written items.

    uv run python -m benchmark.datasets.build            # build (downloads on first run)
    uv run python -m benchmark.datasets.build --seed 7   # different sample
    uv run python -m benchmark.datasets.build --set large  # 1,000+ held-out items
    uv run python -m benchmark.datasets.build --set hard   # 100 SimpleQA items

Raw downloads are cached in data/raw/ (gitignored); the FastAPI docs corpus goes
to benchmark/corpus/fastapi/ (gitignored).
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import random
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx

from benchmark.datasets.handwritten import handwritten_items
from benchmark.schema import BenchItem
from neuroroute.confidence.basic import normalize_answer

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "benchmark" / "datasets" / "mixed.jsonl"
DEFAULT_RAW = ROOT / "data" / "raw"
CORPUS_DIR = ROOT / "benchmark" / "corpus" / "fastapi"

HF_ROWS = "https://datasets-server.huggingface.co/rows"
PAGE = 100  # max rows per datasets-server request

FASTAPI_TAG = "0.115.0"
FASTAPI_RAW = (
    f"https://raw.githubusercontent.com/fastapi/fastapi/{FASTAPI_TAG}/docs/en/docs/tutorial"
)
CORPUS_PAGES = (
    "first-steps", "path-params", "query-params", "body", "query-params-str-validations",
    "path-params-numeric-validations", "response-model", "response-status-code", "request-forms",
    "request-files", "handling-errors", "path-operation-configuration", "encoder", "body-updates",
    "dependencies/index", "security/index", "middleware", "cors", "background-tasks", "testing",
    "static-files", "bigger-applications",
)  # fmt: skip

# (dataset, config, split, rows to pool from)
GSM8K = ("openai/gsm8k", "main", "test", 1319)
MBPP = ("google-research-datasets/mbpp", "sanitized", "test", 257)
TRIVIA = ("mandarjoshi/trivia_qa", "rc.nocontext", "validation", 500)

COUNTS = {"factual": 70, "math": 60, "code": 45}

# Large held-out set: everything not in mixed.jsonl, from wider pools.
TRIVIA_LARGE = ("mandarjoshi/trivia_qa", "rc.nocontext", "validation", 2000)
LARGE_COUNTS = {"factual": 450, "math": 400, "code": 257}
LARGE_OUT = ROOT / "benchmark" / "datasets" / "large.jsonl"

# Hard factual set: SimpleQA, short answers graded by the LLM judge.
SIMPLEQA = ("basicv8vc/SimpleQA", "default", "test", 500)
HARD_COUNT = 100
HARD_OUT = ROOT / "benchmark" / "datasets" / "hard.jsonl"


def _slug(*parts: str | int) -> str:
    return "_".join(re.sub(r"[^A-Za-z0-9.-]+", "-", str(p)) for p in parts)


def fetch_rows(
    dataset: str,
    config: str,
    split: str,
    total: int,
    *,
    raw_dir: Path,
    client: httpx.Client,
) -> list[dict[str, Any]]:
    """Rows [0, total) of a HF dataset split, one cached JSON file per page."""
    rows: list[dict[str, Any]] = []
    cache_dir = raw_dir / "hf"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for offset in range(0, total, PAGE):
        length = min(PAGE, total - offset)
        path = cache_dir / f"{_slug(dataset, config, split, offset, length)}.json"
        if path.exists():
            payload = json.loads(path.read_text())
        else:
            params = {"dataset": dataset, "config": config, "split": split,
                      "offset": offset, "length": length}  # fmt: skip
            response = client.get(HF_ROWS, params=params)
            response.raise_for_status()
            payload = response.json()
            path.write_text(json.dumps(payload))
        rows.extend(entry["row"] for entry in payload.get("rows", []))
    return rows


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = ast.literal_eval(value)
        return list(parsed)
    return []


def gsm8k_item(row: dict[str, Any], index: int) -> BenchItem:
    final = row["answer"].split("####")[-1].strip().replace(",", "")
    return BenchItem(
        id=f"gsm8k-{index:04d}", query=row["question"], category="math", checker="numeric",
        expected={"value": float(final)}, source="openai/gsm8k:test",
    )  # fmt: skip


def mbpp_item(row: dict[str, Any]) -> BenchItem:
    tests = _as_list(row["test_list"])
    query = f"{row['prompt'].strip()}\nYour code should pass this test:\n{tests[0]}"
    return BenchItem(
        id=f"mbpp-{row['task_id']}", query=query, category="code", checker="code",
        expected={"tests": tests, "imports": _as_list(row.get("test_imports"))},
        source="google-research-datasets/mbpp:sanitized/test",
    )  # fmt: skip


def trivia_item(row: dict[str, Any]) -> BenchItem:
    answer = row["answer"]
    if isinstance(answer, str):
        answer = ast.literal_eval(answer)
    aliases = list(dict.fromkeys([answer.get("value", ""), *answer.get("aliases", [])]))
    # An alias already in the question would let an answer pass by echoing the question.
    question = f" {normalize_answer(row['question'])} "
    aliases = [a for a in aliases if a and f" {normalize_answer(a)} " not in question]
    return BenchItem(
        id=f"trivia-{row['question_id']}", query=row["question"], category="factual",
        checker="exact", expected={"aliases": aliases},
        source="mandarjoshi/trivia_qa:rc.nocontext/validation",
    )  # fmt: skip


def simpleqa_item(row: dict[str, Any], index: int) -> BenchItem:
    return BenchItem(
        id=f"simpleqa-{index:04d}", query=row["problem"], category="factual",
        checker="judge", expected={"reference": row["answer"]}, source="basicv8vc/SimpleQA:test",
    )  # fmt: skip


def sample(rows: list[Any], count: int, rng: random.Random) -> list[Any]:
    return rng.sample(rows, min(count, len(rows)))


def download_corpus(client: httpx.Client, corpus_dir: Path = CORPUS_DIR) -> int:
    """Download the pinned FastAPI tutorial pages that are not present yet."""
    corpus_dir.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for page in CORPUS_PAGES:
        path = corpus_dir / f"{page.replace('/', '-')}.md"
        if path.exists():
            continue
        response = client.get(f"{FASTAPI_RAW}/{page}.md")
        response.raise_for_status()
        path.write_text(response.text)
        fetched += 1
    return fetched


def build_items(
    seed: int, raw_dir: Path, client: httpx.Client, counts: dict[str, int] = COUNTS
) -> list[BenchItem]:
    rng = random.Random(seed)
    gsm = fetch_rows(*GSM8K, raw_dir=raw_dir, client=client)
    mbpp = fetch_rows(*MBPP, raw_dir=raw_dir, client=client)
    trivia = fetch_rows(*TRIVIA, raw_dir=raw_dir, client=client)

    indexed_gsm = list(enumerate(gsm))
    items: list[BenchItem] = [trivia_item(r) for r in sample(trivia, counts["factual"], rng)]
    items += [gsm8k_item(r, i) for i, r in sample(indexed_gsm, counts["math"], rng)]
    items += [mbpp_item(r) for r in sample(mbpp, counts["code"], rng)]
    items += handwritten_items()
    rng.shuffle(items)
    items = [item.model_copy(update={"split": assign_split(item.id)}) for item in items]
    ids = [item.id for item in items]
    duplicates = [i for i, n in Counter(ids).items() if n > 1]
    if duplicates:
        raise ValueError(f"duplicate item ids: {duplicates[:5]}")
    return items


def build_large(
    seed: int, raw_dir: Path, client: httpx.Client, exclude: set[str],
    counts: dict[str, int] = LARGE_COUNTS,
) -> list[BenchItem]:  # fmt: skip
    """GSM8K, TriviaQA and MBPP items that are not in `exclude`, all in the test split."""
    rng = random.Random(seed)
    gsm = [gsm8k_item(r, i) for i, r in enumerate(fetch_rows(*GSM8K, raw_dir=raw_dir,
                                                               client=client))]  # fmt: skip
    mbpp = [mbpp_item(r) for r in fetch_rows(*MBPP, raw_dir=raw_dir, client=client)]
    trivia = [trivia_item(r) for r in fetch_rows(*TRIVIA_LARGE, raw_dir=raw_dir, client=client)]
    trivia = [t for t in trivia if t.expected["aliases"]]
    pools = {"factual": trivia, "math": gsm, "code": mbpp}
    items: list[BenchItem] = []
    for category, pool in pools.items():
        fresh = list({i.id: i for i in pool if i.id not in exclude}.values())
        items += sample(fresh, counts[category], rng)
    rng.shuffle(items)
    return [item.model_copy(update={"split": "test"}) for item in items]


def build_hard(seed: int, raw_dir: Path, client: httpx.Client, count: int = HARD_COUNT):
    rng = random.Random(seed)
    rows = list(enumerate(fetch_rows(*SIMPLEQA, raw_dir=raw_dir, client=client)))
    return [simpleqa_item(r, i).model_copy(update={"split": "test"})
            for i, r in sample(rows, count, rng)]  # fmt: skip


TRAIN_FRACTION = 0.6


def assign_split(item_id: str, train_fraction: float = TRAIN_FRACTION) -> str:
    """Stable train/test assignment from a hash of the id (independent of sampling)."""
    bucket = int(hashlib.sha256(item_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "train" if bucket < train_fraction else "test"


def write_jsonl(items: Iterable[BenchItem], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as fh:
        for item in items:
            fh.write(item.model_dump_json(exclude_defaults=False) + "\n")


def load_items(path: Path = DEFAULT_OUT) -> list[BenchItem]:
    return [BenchItem.model_validate_json(line) for line in path.read_text().splitlines() if line]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--set", choices=["mixed", "large", "hard"], default="mixed")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--no-corpus", action="store_true", help="skip the docs download")
    args = parser.parse_args(argv)

    if args.set != "mixed":
        out = args.out or (LARGE_OUT if args.set == "large" else HARD_OUT)
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            if args.set == "large":
                exclude = {item.id for item in load_items(DEFAULT_OUT)}
                items = build_large(args.seed, args.raw_dir, client, exclude)
            else:
                items = build_hard(args.seed, args.raw_dir, client)
        write_jsonl(items, out)
        print(f"wrote {len(items)} items to {out}")
        print("by category:", dict(sorted(Counter(item.category for item in items).items())))
        return
    args.out = args.out or DEFAULT_OUT
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        items = build_items(args.seed, args.raw_dir, client)
        corpus = 0 if args.no_corpus else download_corpus(client)
    write_jsonl(items, args.out)
    counts = Counter(item.category for item in items)
    print(f"wrote {len(items)} items to {args.out}")
    print("by category:", dict(sorted(counts.items())))
    print("by split:", dict(Counter(item.split for item in items)))
    print("placeholders:", sum(item.placeholder for item in items))
    if not args.no_corpus:
        print(f"corpus: {CORPUS_DIR} ({corpus} new pages)")


if __name__ == "__main__":
    main()
