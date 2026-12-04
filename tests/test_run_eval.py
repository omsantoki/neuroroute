from __future__ import annotations

import json

import pytest

from benchmark.checkers import Checker
from benchmark.plots import pareto_front, write_plots
from benchmark.run_eval import (
    CacheMiss,
    ResponseCache,
    build_report,
    evaluate,
    render_markdown,
    select_items,
    write_report,
)
from benchmark.schema import BenchItem, SystemAnswer

ITEMS = [
    BenchItem(
        id="a", query="hi", category="chat", checker="exact", expected={"aliases": ["hello"]}
    ),
    BenchItem(
        id="b", query="2+2", category="math", checker="numeric", expected={"value": 4}, split="test"
    ),
    BenchItem(id="c", query="img", category="image", checker="judge", placeholder=True),
]


class FakeSystem:
    def __init__(self, name: str, answers: dict[str, str], fail: set[str] = frozenset()):
        self.name = name
        self.answers = answers
        self.fail = fail
        self.calls = 0

    def config(self) -> dict:
        return {"name": self.name}

    async def answer(self, item: BenchItem) -> SystemAnswer:
        self.calls += 1
        if item.id in self.fail:
            raise RuntimeError("provider down")
        return SystemAnswer(answer=self.answers[item.id], cost_usd=0.001, latency_ms=10,
                            calls=1, escalations=1 if item.id == "b" else 0)  # fmt: skip


async def test_error_is_isolated_and_placeholder_skipped(tmp_path) -> None:
    system = FakeSystem("s", {"a": "hello!", "b": "4"}, fail={"b"})
    records = await evaluate(ITEMS, [system], Checker(), ResponseCache(tmp_path / "c.jsonl"))
    by_id = {r.item_id: r for r in records}
    assert by_id["a"].correct and by_id["a"].status == "ok"
    assert by_id["b"].status == "error" and not by_id["b"].correct
    assert "provider down" in by_id["b"].error
    assert by_id["c"].status == "skipped"
    assert system.calls == 2


async def test_cached_replay_makes_no_calls_and_matches(tmp_path) -> None:
    path = tmp_path / "cache.jsonl"
    first_system = FakeSystem("s", {"a": "hello", "b": "Final answer: 4"})
    first = await evaluate(ITEMS, [first_system], Checker(), ResponseCache(path))
    replay_system = FakeSystem("s", {})
    replay = await evaluate(ITEMS, [replay_system], Checker(), ResponseCache(path),
                            cached_only=True)  # fmt: skip
    assert replay_system.calls == 0
    strip = lambda rs: [(r.item_id, r.correct, r.cost_usd) for r in rs]  # noqa: E731
    assert strip(first) == strip(replay)
    assert all(r.cached for r in replay if r.status == "ok")


async def test_cached_only_miss_raises(tmp_path) -> None:
    with pytest.raises(CacheMiss):
        await evaluate(ITEMS, [FakeSystem("s", {})], Checker(), ResponseCache(None),
                       cached_only=True)  # fmt: skip


async def test_errors_are_not_cached(tmp_path) -> None:
    path = tmp_path / "cache.jsonl"
    await evaluate(ITEMS, [FakeSystem("s", {"a": "x"}, fail={"b"})], Checker(), ResponseCache(path))
    assert len(path.read_text().splitlines()) == 1


async def test_report_markdown_and_plots(tmp_path) -> None:
    systems = [FakeSystem("neuroroute", {"a": "hello", "b": "4"}),
               FakeSystem("fixed_large", {"a": "hello", "b": "5"})]  # fmt: skip
    records = await evaluate(ITEMS, systems, Checker(), ResponseCache(None))
    meta = {"timestamp": "T", "items": 3, "skipped_placeholders": 1, "judge_cost_usd": 0.0}
    report = build_report(records, systems, meta)
    assert report["metrics"]["neuroroute"]["overall"]["accuracy"] == 1.0
    assert report["headline"]["neuroroute_vs_fixed_large"]["accuracy_delta_pts"] == 50
    markdown = render_markdown(report)
    assert "| neuroroute | 100.0% |" in markdown and "## Accuracy by category" in markdown
    assert report["metrics_by_split"]["test"]["neuroroute"]["overall"]["n"] == 1
    assert "## Held-out test split (n=1)" in markdown
    json_path, md_path = write_report(report, tmp_path, "T")
    assert json.loads(json_path.read_text())["meta"]["items"] == 3 and md_path.exists()
    plots = write_plots(report, tmp_path, "T")
    assert all(p.exists() and p.stat().st_size > 0 for p in plots)


def test_select_items() -> None:
    assert [i.id for i in select_items(ITEMS, limit=2)] == ["a", "b"]
    assert [i.id for i in select_items(ITEMS, categories=["math"])] == ["b"]
    assert [i.id for i in select_items(ITEMS, split="test")] == ["b"]


def test_pareto_front() -> None:
    points = [("cheap", 0.001, 60.0), ("mid", 0.01, 80.0), ("bad", 0.02, 70.0), ("big", 0.05, 85.0)]
    assert [p[0] for p in pareto_front(points)] == ["cheap", "mid", "big"]


async def test_refresh_reanswers_only_named_systems(tmp_path) -> None:
    path = tmp_path / "cache.jsonl"
    answers = {"a": "hello", "b": "Final answer: 4"}
    await evaluate(ITEMS, [FakeSystem("old", answers), FakeSystem("base", answers)], Checker(),
                   ResponseCache(path))  # fmt: skip
    changed, baseline = FakeSystem("old", answers), FakeSystem("base", {})
    records = await evaluate(ITEMS, [changed, baseline], Checker(), ResponseCache(path),
                             refresh={"old"})  # fmt: skip
    assert changed.calls == 2 and baseline.calls == 0
    assert not any(r.cached for r in records if r.system == "old" and r.status == "ok")
    assert all(r.cached for r in records if r.system == "base" and r.status == "ok")
    assert len(path.read_text().splitlines()) == 6  # the refreshed answers were cached again


def test_oracle_takes_the_cheapest_correct_tier() -> None:
    from benchmark.metrics import calibration, oracle, wilson_interval
    from benchmark.schema import ItemResult

    def row(system: str, item: str, correct: bool, cost: float, conf: float | None = None):
        return ItemResult(system=system, item_id=item, category="math", split="test",
                          status="ok", correct=correct, cost_usd=cost, confidence=conf)  # fmt: skip

    records = [
        row("fixed_small", "a", False, 0.001), row("fixed_mid", "a", True, 0.002),
        row("fixed_large", "a", True, 0.01), row("fixed_small", "b", False, 0.001),
        row("fixed_mid", "b", False, 0.002), row("fixed_large", "b", False, 0.01),
    ]  # fmt: skip
    perfect = oracle(records)
    assert perfect is not None and perfect["correct"] == 1
    assert perfect["avg_cost_usd"] == (0.002 + 0.001) / 2
    buckets = calibration(
        [row("neuroroute", "a", True, 0, 0.95), row("neuroroute", "b", False, 0, 0.3)]
    )
    assert [(b["n"], b["accuracy"]) for b in buckets] == [(1, 0.0), (1, 1.0)]
    low, high = wilson_interval(90, 100)
    assert low < 0.9 < high and high - low < 0.13
