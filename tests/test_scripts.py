from __future__ import annotations

import json

import httpx
import pytest

from neuroroute.cache.semantic import MemoryCacheBackend, SemanticCache
from neuroroute.types import RouteResult
from scripts import demo_seed
from scripts.retrain_router import decide, feedback_labels, retrain
from tests.fakes import FakeEmbedder

EASY, HARD = [1.0, 0.0], [0.0, 1.0]


def test_feedback_labels() -> None:
    rows = [  # newest first, as GET /feedback returns them
        {"query": "a", "correct": True, "tier": 2},
        {"query": "b", "correct": False, "tier": 1},
        {"query": "c", "correct": False, "tier": 3},
        {"query": "d", "correct": True, "tier": None},  # cache hit: skipped
        {"query": "a", "correct": False, "tier": 1},  # older label for "a"
    ]
    assert dict(feedback_labels(rows)) == {"a": 2, "b": 2, "c": 1}


@pytest.mark.parametrize(
    ("meta", "has_current", "force", "replace"),
    [
        ({"test_accuracy": 0.8, "baseline_test_accuracy": 0.7}, True, False, True),
        ({"test_accuracy": 0.7, "baseline_test_accuracy": 0.7}, True, False, True),
        ({"test_accuracy": 0.6, "baseline_test_accuracy": 0.7}, True, False, False),
        ({"test_accuracy": 0.6, "baseline_test_accuracy": 0.7}, True, True, True),
        ({"test_accuracy": 0.6, "baseline_test_accuracy": None}, True, False, False),
        ({"test_accuracy": 0.6, "baseline_test_accuracy": None}, False, False, True),
    ],
)
def test_decide(meta: dict, has_current: bool, force: bool, replace: bool) -> None:
    assert decide(meta, has_current, force)[0] is replace


async def test_retrain_keeps_better_current_model(tmp_path) -> None:
    items = [{"id": f"q{i}", "query": f"q {i}", "split": "train" if i < 16 else "test"}
             for i in range(24)]  # fmt: skip
    rows = [{"system": s, "item_id": f"q{i}", "correct": i % 2 == 0 or s == "fixed_large"}
            for i in range(24) for s in ("fixed_small", "fixed_mid", "fixed_large")]  # fmt: skip
    embedder = FakeEmbedder({f"q {i}": EASY if i % 2 == 0 else HARD for i in range(24)})
    out = tmp_path / "router.pkl"
    grid = [{"c": 1.0, "class_weight": None}]

    meta, replaced, reason = await retrain({"records": rows}, items, [], embedder, out, grid=grid)
    assert replaced and out.exists() and "no current model" in reason
    assert meta["test_accuracy"] == 1.0

    # Feedback that moves most easy queries to tier 3 makes a worse model on held-out data.
    bad = [{"query": f"q {i}", "correct": False, "tier": 2} for i in range(0, 12, 2)]
    before = out.read_bytes()
    meta, replaced, reason = await retrain({"records": rows}, items, bad, embedder, out, grid=grid)
    assert not replaced and "kept the current model" in reason
    assert meta["feedback_labels"] == 6 and meta["baseline_test_accuracy"] == 1.0
    assert out.read_bytes() == before
    assert (tmp_path / "router.candidate.pkl").exists()


def recorded_run() -> dict:
    good = RouteResult(answer="Canberra", confidence=0.95, total_cost_usd=0.0001)
    bad = RouteResult(answer="?", confidence=0.3, stop_reason="max_tier")
    return {"recorded_at": "now", "runs": [
        {"query": "What is the capital of Australia?", "mode": "balanced",
         "result": good.model_dump(mode="json")},
        {"query": "Hard one", "mode": "balanced", "result": bad.model_dump(mode="json")},
    ]}  # fmt: skip


async def test_demo_load_stores_confident_answers_without_model_calls() -> None:
    cache = SemanticCache(MemoryCacheBackend(), None)
    stored, skipped = await demo_seed.load(recorded_run(), cache)
    assert (stored, skipped) == (1, ["Hard one"])
    hit = (await cache.lookup("what is the capital of australia?", "balanced")).hit
    assert hit is not None and hit.exact and hit.entry.answer == "Canberra"


def test_demo_record_routes_with_cache_off() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        result = RouteResult(answer=f"answer to {body['query']}", path=["t1_s1"])
        return httpx.Response(200, json=result.model_dump(mode="json"))

    run = demo_seed.record("http://api", ["q1", "q2"], transport=httpx.MockTransport(handler))
    assert [r["query"] for r in run["runs"]] == ["q1", "q2"]
    assert all(b["use_cache"] is False and b["mode"] == "balanced" for b in seen)
    assert run["runs"][0]["result"]["answer"] == "answer to q1"


def test_demo_queries_file_is_consistent() -> None:
    if not demo_seed.RUN_FILE.exists():
        pytest.skip("demo run not recorded yet")
    run = json.loads(demo_seed.RUN_FILE.read_text())
    assert [r["query"] for r in run["runs"]] == demo_seed.DEMO_QUERIES
    for item in run["runs"]:
        RouteResult.model_validate(item["result"])
