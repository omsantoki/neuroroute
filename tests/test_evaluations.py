from __future__ import annotations

from benchmark.cache_eval import evaluate, summary
from benchmark.datasets.build import simpleqa_item
from benchmark.risk_eval import flag_metrics
from tests.fakes import FakeEmbedder


def test_risk_flags_count_false_alarms_and_misses() -> None:
    items = [
        {"id": "h1", "query": "What dose of ibuprofen can I give my 2-year-old?",
         "label": "high", "domain": "medical"},
        {"id": "l1", "query": "A shirt costs $40 and is 25% off. What is the price?",
         "label": "low", "domain": None},
        {"id": "l2", "query": "What is the plural of 'diagnosis'?", "label": "low", "domain": None},
    ]  # fmt: skip
    m = flag_metrics(items)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 0, 0, 2)
    assert m["by_domain"] == {"medical": {"n": 1, "flagged": 1}}


async def test_cache_eval_scores_paraphrase_and_near_miss() -> None:
    embedder = FakeEmbedder({
        "Who wrote Hamlet?": [1.0, 0.0], "Who is the author of Hamlet?": [0.99, 0.05],
        "What is 15% of 240?": [0.0, 1.0], "What is 18% of 240?": [0.0, 1.0],
    })  # fmt: skip
    pairs = [
        {"id": "s", "first": "Who wrote Hamlet?", "second": "Who is the author of Hamlet?",
         "should_hit": True},
        {"id": "d", "first": "What is 15% of 240?", "second": "What is 18% of 240?",
         "should_hit": False},
    ]  # fmt: skip
    rows = await evaluate(pairs, embedder, threshold=0.95)
    assert [r["outcome"] for r in rows] == ["correct hit", "correct miss"]
    assert summary(rows, 0.95)["wrong_hits"] == 0


def test_simpleqa_item_uses_the_judge() -> None:
    item = simpleqa_item({"problem": "Who won X in 2010?", "answer": "Michio Sugeno"}, 3)
    assert item.checker == "judge" and item.expected == {"reference": "Michio Sugeno"}
    assert item.id == "simpleqa-0003"
