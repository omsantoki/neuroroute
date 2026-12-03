from __future__ import annotations

import fakeredis
import pytest

from neuroroute.cache.semantic import (
    CacheEntry,
    MemoryCacheBackend,
    RedisCacheBackend,
    SemanticCache,
    exact_key,
    is_cacheable,
    normalize_query,
    numbers_in,
)
from neuroroute.types import QueryProfile, RouteResult
from tests.fakes import FakeEmbedder
from tests.test_ladder import EASY, adapters, make_ladder

FRANCE = "What is the capital of France?"
PARAPHRASE = "Which city is the capital of France?"
VECTORS = {
    FRANCE: [1.0, 0.0, 0.0],
    PARAPHRASE: [0.97, 0.243, 0.0],  # cosine ~0.97 with FRANCE
    "Tell me a joke": [0.0, 1.0, 0.0],
    "What is 17% of 240?": [0.0, 0.0, 1.0],
    "What is 18% of 240?": [0.0, 0.01, 1.0],  # cosine ~0.99995
}


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def answered(answer: str = "Paris", **kw) -> RouteResult:
    return RouteResult(answer=answer, confidence=0.93, total_cost_usd=0.0004, **kw)


@pytest.fixture(params=["memory", "redis"])
def backend(request: pytest.FixtureRequest):
    if request.param == "memory":
        return MemoryCacheBackend()
    return RedisCacheBackend("", client=fakeredis.FakeAsyncRedis())


def make_cache(backend, embedder: FakeEmbedder | None = None, **kw) -> SemanticCache:
    embedder = embedder if embedder is not None else FakeEmbedder(VECTORS, default=[0, 0, 0.5])
    return SemanticCache(backend, embedder, **kw)


def test_normalization_and_numbers() -> None:
    assert normalize_query("  What IS\n the  Capital? ") == "what is the capital?"
    assert numbers_in("Is 1,250 more than 3.5 and 7?") == ("1250", "3.5", "7")
    assert exact_key("cheap", "Hi there") == exact_key("cheap", "  hi   THERE ")
    assert exact_key("cheap", "Hi there") != exact_key("best", "Hi there")


async def test_exact_hit_needs_no_embedding(backend) -> None:
    embedder = FakeEmbedder(VECTORS)
    cache = make_cache(backend, embedder)
    assert await cache.store(FRANCE, "balanced", answered(), [1.0, 0.0, 0.0])
    lookup = await cache.lookup("  what is the capital of FRANCE? ", "balanced")
    assert lookup.hit is not None and lookup.hit.exact and lookup.hit.similarity == 1.0
    assert lookup.hit.entry.answer == "Paris"
    assert embedder.calls == 0 and lookup.cost_usd == 0.0
    node = lookup.node()
    assert node.output == "hit" and node.tokens_in == 0 and node.model is None


async def test_paraphrase_hits_above_threshold(backend) -> None:
    cache = make_cache(backend, threshold=0.95)
    await cache.store(FRANCE, "balanced", answered(), VECTORS[FRANCE])
    lookup = await cache.lookup(PARAPHRASE, "balanced")
    assert lookup.hit is not None and not lookup.hit.exact
    assert lookup.hit.similarity == pytest.approx(0.97, abs=0.01)
    assert lookup.embedding is not None and lookup.vector == VECTORS[PARAPHRASE]
    assert (await make_cache(backend, threshold=0.99).lookup(PARAPHRASE, "balanced")).hit is None


async def test_unrelated_query_and_other_mode_miss(backend) -> None:
    cache = make_cache(backend)
    await cache.store(FRANCE, "balanced", answered(), VECTORS[FRANCE])
    assert (await cache.lookup("Tell me a joke", "balanced")).hit is None
    assert (await cache.lookup(FRANCE, "best")).hit is None
    assert (await cache.lookup(PARAPHRASE, "cheap")).hit is None


async def test_different_numbers_never_match(backend) -> None:
    cache = make_cache(backend)
    query = "What is 17% of 240?"
    await cache.store(query, "balanced", answered("40.8"), VECTORS[query])
    lookup = await cache.lookup("What is 18% of 240?", "balanced")
    assert lookup.hit is None


async def test_entries_expire() -> None:
    clock = Clock()
    cache = make_cache(MemoryCacheBackend(clock), ttl_s=60)
    await cache.store(FRANCE, "balanced", answered(), VECTORS[FRANCE])
    clock.now += 61
    assert (await cache.lookup(FRANCE, "balanced")).hit is None
    assert (await cache.lookup(PARAPHRASE, "balanced")).hit is None
    assert await cache.backend.vectors("balanced") == {}  # stale vector dropped on match


async def test_oldest_entries_are_pruned(backend) -> None:
    cache = make_cache(backend, max_entries=2)
    for index, query in enumerate(["q one", "q two", "q three"]):
        await cache.store(query, "cheap", answered(f"a{index}"), [1.0, float(index), 0.0])
    assert (await cache.lookup("q one", "cheap", semantic=False)).hit is None
    assert (await cache.lookup("q three", "cheap", semantic=False)).hit is not None
    assert len(await backend.vectors("cheap")) == 2


async def test_invalidate_removes_the_serving_entry(backend) -> None:
    cache = make_cache(backend)
    await cache.store(FRANCE, "balanced", answered(), VECTORS[FRANCE])
    assert await cache.invalidate(PARAPHRASE, "balanced")
    assert (await cache.lookup(FRANCE, "balanced")).hit is None
    assert not await cache.invalidate(FRANCE, "balanced")


async def test_store_without_vector_is_exact_only(backend) -> None:
    cache = make_cache(backend)
    await cache.store(FRANCE, "balanced", answered(), None)
    assert (await cache.lookup(FRANCE, "balanced")).hit is not None
    assert (await cache.lookup(PARAPHRASE, "balanced")).hit is None


async def test_backend_failure_is_a_miss() -> None:
    class Down(MemoryCacheBackend):
        async def exact_id(self, key: str) -> str | None:
            raise ConnectionError("refused")

        async def put(self, *args, **kwargs) -> None:
            raise ConnectionError("refused")

    cache = make_cache(Down())
    lookup = await cache.lookup(FRANCE, "balanced")
    assert lookup.hit is None and lookup.error and "ConnectionError" in lookup.error
    assert not await cache.store(FRANCE, "balanced", answered(), None)


async def test_embedding_failure_still_allows_exact_hits() -> None:
    backend = MemoryCacheBackend()
    cache = make_cache(backend, FakeEmbedder(fail=True))
    await cache.store(FRANCE, "balanced", answered(), None)
    assert (await cache.lookup(FRANCE, "balanced")).hit is not None
    miss = await cache.lookup(PARAPHRASE, "balanced")
    assert miss.hit is None and miss.error is not None


def test_entry_round_trip() -> None:
    entry = CacheEntry.from_result(FRANCE, "cheap", answered(query_id="abc"))
    again = CacheEntry.from_json(entry.to_json())
    assert again == entry and again.query_id == "abc" and again.cost_usd == 0.0004


def test_only_confident_answers_are_cacheable() -> None:
    assert is_cacheable(answered(), QueryProfile(difficulty=1))
    assert not is_cacheable(answered(stop_reason="max_tier"), None)
    assert not is_cacheable(answered(""), None)
    assert not is_cacheable(answered(cache_hit=True), None)
    web = QueryProfile(difficulty=2, needs_tools=["web_search"])
    assert not is_cacheable(answered(), web)


# -- in the ladder -------------------------------------------------------------


def cached_ladder(fakes, embedder: FakeEmbedder | None = None, **kw):
    embedder = embedder or FakeEmbedder({EASY: [1.0, 0.0]}, default=[0.0, 1.0])
    cache = SemanticCache(MemoryCacheBackend(), embedder, **kw)
    ladder, store = make_ladder(fakes, cache=cache)
    return ladder, store, cache


async def test_repeat_is_served_from_cache_with_zero_cost() -> None:
    fakes = adapters(["William Shakespeare", "Shakespeare"])
    ladder, store, _ = cached_ladder(fakes)
    first = await ladder.route(EASY)
    assert not first.cache_hit and first.path[0] == "cache"
    assert first.nodes[0].output == "miss"
    calls = len(fakes["openai:tier1-model"].calls)

    second = await ladder.route(EASY)
    assert second.cache_hit and second.cached_from == first.query_id
    assert second.answer == first.answer and second.confidence == first.confidence
    assert second.path == ["cache"] and second.total_cost_usd == 0.0
    assert second.attempts == [] and "exact match" in second.notes[0]
    assert len(fakes["openai:tier1-model"].calls) == calls  # no model call
    events = [e for e in store.events if e["query_id"] == second.query_id]
    assert len(events) == 1 and events[0]["cache_hit"] and events[0]["kind"] == "cache"
    assert events[0]["tokens_in"] == events[0]["tokens_out"] == 0
    assert store.queries[-1]["cache_hit"] is True


async def test_use_cache_false_skips_lookup_and_store() -> None:
    fakes = adapters(["William Shakespeare", "Shakespeare"])
    ladder, _, cache = cached_ladder(fakes)
    result = await ladder.route(EASY, use_cache=False)
    assert "cache" not in result.path
    assert (await cache.lookup(EASY, "balanced", semantic=False)).hit is None


async def test_unconfident_routes_are_not_stored() -> None:
    fakes = adapters(["Final answer: 1", "Final answer: 2"], ["Final answer: 3", "Final answer: 4"],
                     ["I'm sorry, but I can't help with that."])  # fmt: skip
    ladder, _, cache = cached_ladder(fakes)
    result = await ladder.route("What is 6 times 7?")
    assert result.stop_reason == "max_tier"
    assert (await cache.lookup("What is 6 times 7?", "balanced", semantic=False)).hit is None


async def test_semantic_miss_cost_is_counted() -> None:
    fakes = adapters(["William Shakespeare", "Shakespeare"])
    ladder, _, _ = cached_ladder(fakes)
    result = await ladder.route(EASY)
    cache_node = result.nodes[0]
    assert cache_node.tokens_in == 10 and cache_node.model == "openai:text-embedding-3-small"
    assert result.total_cost_usd == pytest.approx(sum(n.cost_usd for n in result.nodes))
