"""Semantic response cache checked before routing.

Lookup order for a query in a routing mode:

1. exact: same mode and same text after lowercasing and collapsing whitespace. No model
   or embedding call is made.
2. semantic: the query is embedded and compared with the stored queries of that mode.
   The most similar one at or above the threshold is used, but only when both queries
   contain the same numbers in the same order ("17% of 240" never answers "18% of 240").

Only confident answers to queries without attachments or web search are stored. Every
backend or embedding failure is logged and treated as a miss: the cache never fails a
route.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

import numpy as np

from neuroroute.executor.adapters.embeddings import Embedder, EmbeddingResult
from neuroroute.telemetry.cost import PriceTable, default_price_table
from neuroroute.types import NodeKind, NodeResult, QueryProfile, RouteResult

logger = logging.getLogger(__name__)

_SPACE = re.compile(r"\s+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
PREFIX = "nr:cache"


def normalize_query(text: str) -> str:
    return _SPACE.sub(" ", text.strip().lower())


def numbers_in(text: str) -> tuple[str, ...]:
    """The numbers in a text, in order, with thousands separators removed."""
    return tuple(n.replace(",", "") for n in _NUMBER.findall(text))


def exact_key(mode: str, query: str) -> str:
    digest = hashlib.sha256(f"{mode}\n{normalize_query(query)}".encode()).hexdigest()
    return digest[:32]


@dataclass
class CacheEntry:
    """A stored answer and where it came from."""

    mode: str
    query: str
    answer: str
    confidence: float
    query_id: str  # the route that produced the answer
    cost_usd: float  # what that route cost
    entry_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: float = field(default_factory=time.time)

    def to_json(self) -> bytes:
        return json.dumps(asdict(self)).encode()

    @classmethod
    def from_json(cls, raw: bytes | str) -> CacheEntry:
        return cls(**json.loads(raw))

    @classmethod
    def from_result(cls, query: str, mode: str, result: RouteResult) -> CacheEntry:
        return cls(
            mode=mode, query=query, answer=result.answer, confidence=result.confidence,
            query_id=result.query_id, cost_usd=result.total_cost_usd,
        )  # fmt: skip


@dataclass
class CacheHit:
    entry: CacheEntry
    similarity: float
    exact: bool


@dataclass
class Lookup:
    """Outcome of one lookup, including the embedding so the router can reuse it."""

    hit: CacheHit | None = None
    embedding: EmbeddingResult | None = None
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    error: str | None = None

    @property
    def vector(self) -> list[float] | None:
        return self.embedding.vectors[0] if self.embedding else None

    def node(self) -> NodeResult:
        """The `cache` node recorded in the route's path and telemetry."""
        data: dict[str, Any] = {"hit": self.hit is not None}
        if self.hit is not None:
            data.update(
                exact=self.hit.exact, similarity=round(self.hit.similarity, 4),
                cached_from=self.hit.entry.query_id, original_cost_usd=self.hit.entry.cost_usd,
            )  # fmt: skip
        model = f"{self.embedding.provider}:{self.embedding.model}" if self.embedding else None
        return NodeResult(
            node_id="cache", kind=NodeKind.CACHE, model=model,
            output="hit" if self.hit else "miss", data=data,
            tokens_in=self.embedding.tokens if self.embedding else 0,
            cost_usd=self.cost_usd, latency_ms=self.latency_ms, error=self.error,
        )  # fmt: skip


class CacheBackend(Protocol):
    async def exact_id(self, key: str) -> str | None: ...

    async def get_entry(self, entry_id: str) -> CacheEntry | None: ...

    async def vectors(self, mode: str) -> dict[str, np.ndarray]: ...

    async def put(
        self, entry: CacheEntry, vector: list[float] | None, ttl_s: int, max_entries: int
    ) -> None: ...

    async def delete(self, entry: CacheEntry) -> None: ...

    async def drop_vector(self, mode: str, entry_id: str) -> None: ...

    async def aclose(self) -> None: ...


class MemoryCacheBackend:
    """In-process backend for tests and local runs without Redis."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self.entries: dict[str, tuple[CacheEntry, float]] = {}  # id -> (entry, expires_at)
        self.exact: dict[str, str] = {}
        self.vecs: dict[str, dict[str, np.ndarray]] = {}
        self.order: dict[str, list[str]] = {}

    async def exact_id(self, key: str) -> str | None:
        return self.exact.get(key)

    async def get_entry(self, entry_id: str) -> CacheEntry | None:
        stored = self.entries.get(entry_id)
        if stored is None or stored[1] <= self.clock():
            self.entries.pop(entry_id, None)
            return None
        return stored[0]

    async def vectors(self, mode: str) -> dict[str, np.ndarray]:
        return dict(self.vecs.get(mode, {}))

    async def put(
        self, entry: CacheEntry, vector: list[float] | None, ttl_s: int, max_entries: int
    ) -> None:
        self.entries[entry.entry_id] = (entry, self.clock() + ttl_s)
        self.exact[exact_key(entry.mode, entry.query)] = entry.entry_id
        if vector is not None:
            self.vecs.setdefault(entry.mode, {})[entry.entry_id] = np.asarray(vector, np.float32)
        order = self.order.setdefault(entry.mode, [])
        order.append(entry.entry_id)
        while len(order) > max_entries:
            old = await self.get_entry(order[0])
            if old is not None:
                await self.delete(old)
            else:
                await self.drop_vector(entry.mode, order[0])

    async def delete(self, entry: CacheEntry) -> None:
        self.entries.pop(entry.entry_id, None)
        key = exact_key(entry.mode, entry.query)
        if self.exact.get(key) == entry.entry_id:
            del self.exact[key]
        await self.drop_vector(entry.mode, entry.entry_id)

    async def drop_vector(self, mode: str, entry_id: str) -> None:
        self.vecs.get(mode, {}).pop(entry_id, None)
        order = self.order.get(mode, [])
        if entry_id in order:
            order.remove(entry_id)

    async def aclose(self) -> None:
        return None


class RedisCacheBackend:
    """Redis layout: entry JSON and exact keys with a TTL, one vector hash and one
    insertion-order sorted set per mode (for pruning the oldest entries)."""

    def __init__(self, url: str, *, timeout_s: float = 1.0, client: Any = None) -> None:
        if client is None:
            from redis.asyncio import Redis

            client = Redis.from_url(url, socket_timeout=timeout_s, socket_connect_timeout=timeout_s)
        self.redis = client

    @staticmethod
    def _k(*parts: str) -> str:
        return ":".join((PREFIX, *parts))

    async def exact_id(self, key: str) -> str | None:
        raw = await self.redis.get(self._k("exact", key))
        return raw.decode() if isinstance(raw, bytes) else raw

    async def get_entry(self, entry_id: str) -> CacheEntry | None:
        raw = await self.redis.get(self._k("entry", entry_id))
        return CacheEntry.from_json(raw) if raw else None

    async def vectors(self, mode: str) -> dict[str, np.ndarray]:
        raw = await self.redis.hgetall(self._k("vectors", mode))
        return {
            (k.decode() if isinstance(k, bytes) else k): np.frombuffer(v, dtype=np.float32)
            for k, v in raw.items()
        }

    async def put(
        self, entry: CacheEntry, vector: list[float] | None, ttl_s: int, max_entries: int
    ) -> None:
        mode = entry.mode
        pipe = self.redis.pipeline(transaction=False)
        pipe.set(self._k("entry", entry.entry_id), entry.to_json(), ex=ttl_s)
        pipe.set(self._k("exact", exact_key(mode, entry.query)), entry.entry_id, ex=ttl_s)
        if vector is not None:
            blob = np.asarray(vector, dtype=np.float32).tobytes()
            pipe.hset(self._k("vectors", mode), entry.entry_id, blob)
            pipe.expire(self._k("vectors", mode), ttl_s)
        pipe.zadd(self._k("order", mode), {entry.entry_id: entry.created_at})
        pipe.expire(self._k("order", mode), ttl_s)
        pipe.zcard(self._k("order", mode))
        *_, size = await pipe.execute()
        if size > max_entries:
            oldest = await self.redis.zrange(self._k("order", mode), 0, size - max_entries - 1)
            for raw_id in oldest:
                entry_id = raw_id.decode() if isinstance(raw_id, bytes) else raw_id
                old = await self.get_entry(entry_id)
                if old is not None:
                    await self.delete(old)
                else:
                    await self.drop_vector(mode, entry_id)

    async def delete(self, entry: CacheEntry) -> None:
        key = self._k("exact", exact_key(entry.mode, entry.query))
        if await self.exact_id(exact_key(entry.mode, entry.query)) == entry.entry_id:
            await self.redis.delete(key)
        await self.redis.delete(self._k("entry", entry.entry_id))
        await self.drop_vector(entry.mode, entry.entry_id)

    async def drop_vector(self, mode: str, entry_id: str) -> None:
        await self.redis.hdel(self._k("vectors", mode), entry_id)
        await self.redis.zrem(self._k("order", mode), entry_id)

    async def aclose(self) -> None:
        close = getattr(self.redis, "aclose", None) or self.redis.close
        await close()


def is_cacheable(result: RouteResult, profile: QueryProfile | None) -> bool:
    """Only confident answers; never web-search queries (their answers go stale)."""
    if result.stop_reason != "confident" or not result.answer.strip() or result.cache_hit:
        return False
    return profile is None or "web_search" not in profile.needs_tools


class SemanticCache:
    """Exact + embedding-similarity cache of routed answers, scoped by routing mode."""

    def __init__(
        self,
        backend: CacheBackend,
        embedder: Embedder | None,
        *,
        threshold: float = 0.95,
        ttl_s: int = 7 * 24 * 3600,
        max_entries: int = 2000,
        prices: PriceTable | None = None,
    ) -> None:
        self.backend = backend
        self.embedder = embedder
        self.threshold = threshold
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.prices = prices or default_price_table()

    async def lookup(self, query: str, mode: str, *, semantic: bool = True) -> Lookup:
        """Find a stored answer. A failure is reported in `error` and counts as a miss."""
        start = time.perf_counter()
        lookup = Lookup()
        try:
            await self._lookup(query, mode, lookup, semantic)
        except Exception as exc:  # the cache must never fail a route
            logger.warning("cache lookup failed (%s: %s)", type(exc).__name__, exc)
            lookup.hit = None
            lookup.error = f"cache unavailable ({type(exc).__name__})"
        lookup.latency_ms = (time.perf_counter() - start) * 1000
        return lookup

    async def _lookup(self, query: str, mode: str, lookup: Lookup, semantic: bool) -> None:
        entry_id = await self.backend.exact_id(exact_key(mode, query))
        if entry_id is not None:
            entry = await self.backend.get_entry(entry_id)
            if entry is not None:
                lookup.hit = CacheHit(entry, 1.0, exact=True)
                return
        if not semantic or self.embedder is None:
            return
        lookup.embedding = await self.embedder.embed([query])
        lookup.cost_usd = self.prices.cost(self.embedder.model_ref, lookup.embedding.tokens, 0).usd
        stored = await self.backend.vectors(mode)
        if not stored:
            return
        ids = list(stored)
        matrix = np.stack([stored[i] for i in ids])
        vector = np.asarray(lookup.embedding.vectors[0], dtype=np.float32)
        if matrix.shape[1] != vector.shape[0]:  # embedding model changed since storing
            return
        norms = np.linalg.norm(matrix, axis=1) * float(np.linalg.norm(vector))
        scores = matrix @ vector / np.where(norms == 0, 1.0, norms)
        wanted = numbers_in(query)
        for index in np.argsort(-scores):
            score = float(scores[index])
            if score < self.threshold:
                break
            entry = await self.backend.get_entry(ids[index])
            if entry is None:  # expired: forget its vector
                await self.backend.drop_vector(mode, ids[index])
                continue
            if numbers_in(entry.query) == wanted:
                lookup.hit = CacheHit(entry, score, exact=False)
                return

    async def store(
        self, query: str, mode: str, result: RouteResult, vector: list[float] | None = None
    ) -> bool:
        """Store a routed answer. Returns False (and logs) if the backend fails."""
        try:
            entry = CacheEntry.from_result(query, mode, result)
            await self.backend.put(entry, vector, self.ttl_s, self.max_entries)
        except Exception as exc:
            logger.warning("cache store failed (%s: %s)", type(exc).__name__, exc)
            return False
        return True

    async def invalidate(self, query: str, mode: str) -> bool:
        """Remove the entry that would answer `query` in `mode`. True if one was removed."""
        lookup = await self.lookup(query, mode)
        if lookup.hit is None:
            return False
        try:
            await self.backend.delete(lookup.hit.entry)
        except Exception as exc:
            logger.warning("cache invalidate failed (%s: %s)", type(exc).__name__, exc)
            return False
        return True

    async def aclose(self) -> None:
        await self.backend.aclose()
