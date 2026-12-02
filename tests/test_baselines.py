from __future__ import annotations

import pytest

from benchmark.baselines import FixedLargeFullBaseline, FixedTierBaseline
from benchmark.retrieval import Chunk, Retriever, chunk_markdown
from benchmark.schema import BenchItem
from neuroroute.planner.policy import load_policy
from neuroroute.telemetry.cost import ModelPrice, PriceTable
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder

PRICES = PriceTable({
    "small": ModelPrice(input=0.05, output=0.40),
    "large": ModelPrice(input=5.0, output=30.0),
    "verifier": ModelPrice(input=0.25, output=2.0),
    "text-embedding-3-small": ModelPrice(input=0.02, output=0.0),
})  # fmt: skip
ITEM = BenchItem(id="m1", query="What is 6 times 7?", category="math", checker="numeric",
                 expected={"value": 42})  # fmt: skip


async def test_fixed_tier_makes_one_call_with_task_prompt() -> None:
    adapter = FakeAdapter("large", ["Final answer: 42"], tokens=(100, 50))
    adapters = FakeAdapters({"openai:large": adapter})
    baseline = FixedTierBaseline("fixed_large", 3, "openai:large", adapters, load_policy(), PRICES)
    answer = await baseline.answer(ITEM)
    assert len(adapter.calls) == 1 and answer.calls == 1
    assert answer.answer == "Final answer: 42" and answer.tiers == [3]
    assert answer.cost_usd == pytest.approx((100 * 5.0 + 50 * 30.0) / 1e6)
    assert "Final answer" in adapter.calls[0][0]["content"]  # math prompt
    assert adapter.options[0].reasoning_effort == "low"


def _full(verdict: str):
    large = FakeAdapter("large", ["Final answer: 41", "Final answer: 42"], tokens=(1000, 100))
    verifier = FakeAdapter("verifier", [verdict], tokens=(200, 20))
    embedder = FakeEmbedder({"multiplication table": [1.0, 0.0]}, default=[0.0, 1.0])
    chunks = [Chunk("a.md", "multiplication table"), Chunk("b.md", "unrelated")]
    adapters = FakeAdapters({"openai:large": large, "openai:verifier": verifier})
    baseline = FixedLargeFullBaseline("fixed_large_full", "openai:large", "openai:verifier",
                                      adapters, load_policy(), Retriever(chunks, embedder),
                                      top_k=1, prices=PRICES)  # fmt: skip
    return baseline, large, verifier


async def test_full_pipeline_approved() -> None:
    baseline, large, verifier = _full('{"approve": true, "feedback": ""}')
    answer = await baseline.answer(ITEM)
    assert len(large.calls) == 1 and len(verifier.calls) == 1
    assert answer.calls == 2 and answer.stop_reason == "approved"
    assert "documentation excerpts" in large.calls[0][0]["content"]
    expected = (1000 * 5 + 100 * 30) / 1e6 + (200 * 0.25 + 20 * 2) / 1e6 + 10 * 0.02 / 1e6
    assert answer.cost_usd == pytest.approx(expected)


async def test_verifier_rejects_triggers_revision() -> None:
    baseline, large, _ = _full('{"approve": false, "feedback": "wrong product"}')
    answer = await baseline.answer(ITEM)
    assert len(large.calls) == 2
    assert answer.answer == "Final answer: 42" and answer.tiers == [3, 3]
    assert "wrong product" in large.calls[1][-1]["content"]
    assert answer.calls == 3 and answer.stop_reason == "revised"


async def test_retriever_ranks_and_caches(tmp_path) -> None:
    embedder = FakeEmbedder({"q": [1.0, 0.0], "match": [0.9, 0.1], "other": [0.0, 1.0]})
    cache = tmp_path / "vectors.json"
    retriever = Retriever([Chunk("x", "other"), Chunk("y", "match")], embedder, cache)
    hits, tokens = await retriever.search("q", k=1)
    assert hits[0][0].text == "match" and tokens == 10
    assert cache.exists()
    again = Retriever([Chunk("x", "other"), Chunk("y", "match")], embedder, cache)
    calls = embedder.calls
    await again.ensure_index()
    assert embedder.calls == calls  # chunk vectors came from the cache


def test_chunking_respects_size_and_headings() -> None:
    text = "# A\n\n" + ("word " * 300) + "\n\n## B\n\nshort"
    chunks = chunk_markdown(text, "doc.md", max_chars=500)
    assert all(len(c.text) <= 500 for c in chunks)
    assert chunks[-1].text.startswith("## B")


def test_cache_tag_changes_only_with_the_items_prompt() -> None:
    policy = load_policy(calibration=False)
    baseline = FixedTierBaseline("fixed_small", 1, "openai:small", FakeAdapters({}), policy, PRICES)
    math_tag = baseline.cache_tag(ITEM)
    changed = policy.model_copy(deep=True)
    changed.prompts["retrieval"] = "something else"
    other = FixedTierBaseline("fixed_small", 1, "openai:small", FakeAdapters({}), changed, PRICES)
    assert other.cache_tag(ITEM) == math_tag  # math prompt unchanged -> same cache entry
    assert other.config() == baseline.config()
    changed.prompts["math"] = "new math prompt"
    assert other.cache_tag(ITEM) != math_tag
