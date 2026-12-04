"""Usage limits for a public gateway: a per-client rate limit and a daily spending cap.

Both apply to the routing endpoints only (the calls that spend model money). Counters
live in Redis so they hold across restarts; a Redis failure falls back to in-process
counters instead of failing the request.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from fastapi import Request

logger = logging.getLogger(__name__)

PREFIX = "nr:limit"
WINDOW_S = 60


class LimitStore(Protocol):
    async def incr(self, key: str, ttl_s: int) -> int: ...

    async def add(self, key: str, amount: float, ttl_s: int) -> float: ...

    async def total(self, key: str) -> float: ...

    async def aclose(self) -> None: ...


class MemoryLimitStore:
    """In-process counters with expiry."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self.values: dict[str, tuple[float, float]] = {}  # key -> (value, expires_at)

    def _get(self, key: str) -> float:
        value, expires = self.values.get(key, (0.0, 0.0))
        return value if expires > self.clock() else 0.0

    async def incr(self, key: str, ttl_s: int) -> int:
        current = self._get(key)
        expires = self.values[key][1] if current else self.clock() + ttl_s
        self.values[key] = (current + 1, expires)
        return int(current + 1)

    async def add(self, key: str, amount: float, ttl_s: int) -> float:
        value = self._get(key) + amount
        self.values[key] = (value, self.clock() + ttl_s)
        return value

    async def total(self, key: str) -> float:
        return self._get(key)

    async def aclose(self) -> None:
        return None


class RedisLimitStore:
    def __init__(self, url: str, *, timeout_s: float = 1.0, client: Any = None) -> None:
        if client is None:
            from redis.asyncio import Redis

            client = Redis.from_url(url, socket_timeout=timeout_s, socket_connect_timeout=timeout_s)
        self.redis = client

    async def incr(self, key: str, ttl_s: int) -> int:
        pipe = self.redis.pipeline(transaction=False)
        pipe.incr(key)
        pipe.expire(key, ttl_s, nx=True)
        count, _ = await pipe.execute()
        return int(count)

    async def add(self, key: str, amount: float, ttl_s: int) -> float:
        pipe = self.redis.pipeline(transaction=False)
        pipe.incrbyfloat(key, amount)
        pipe.expire(key, ttl_s)
        total, _ = await pipe.execute()
        return float(total)

    async def total(self, key: str) -> float:
        raw = await self.redis.get(key)
        return float(raw) if raw else 0.0

    async def aclose(self) -> None:
        await self.redis.aclose()


class FallbackLimitStore:
    """Uses `primary`; on any error logs once per failure and uses in-memory counters."""

    def __init__(self, primary: LimitStore, fallback: MemoryLimitStore | None = None) -> None:
        self.primary = primary
        self.fallback = fallback or MemoryLimitStore()

    async def _call(self, name: str, *args: Any) -> Any:
        try:
            return await getattr(self.primary, name)(*args)
        except Exception as exc:
            logger.warning("usage limit store failed (%s); counting in memory", type(exc).__name__)
            return await getattr(self.fallback, name)(*args)

    async def incr(self, key: str, ttl_s: int) -> int:
        return int(await self._call("incr", key, ttl_s))

    async def add(self, key: str, amount: float, ttl_s: int) -> float:
        return float(await self._call("add", key, amount, ttl_s))

    async def total(self, key: str) -> float:
        return float(await self._call("total", key))

    async def aclose(self) -> None:
        try:
            await self.primary.aclose()
        except Exception:
            logger.debug("usage limit store close failed", exc_info=True)


def client_address(request: Request, trusted_hops: int) -> str:
    """The caller's address, `trusted_hops` proxies from the right of the forwarded chain."""
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    chain = [part.strip() for part in forwarded.split(",") if part.strip()] + [peer]
    index = len(chain) - 1 - trusted_hops
    return chain[max(index, 0)]


@dataclass
class LimitDecision:
    allowed: bool
    message: str = ""
    retry_after_s: int | None = None


class UsageLimits:
    def __init__(
        self,
        store: LimitStore,
        *,
        per_minute: int = 0,
        daily_budget_usd: float = 0.0,
        trusted_hops: int = 0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.per_minute = per_minute
        self.daily_budget_usd = daily_budget_usd
        self.trusted_hops = trusted_hops
        self.clock = clock

    @property
    def enabled(self) -> bool:
        return self.per_minute > 0 or self.daily_budget_usd > 0

    def _day_key(self) -> str:
        day = datetime.fromtimestamp(self.clock(), UTC).strftime("%Y-%m-%d")
        return f"{PREFIX}:spend:{day}"

    async def check_rate(self, request: Request) -> LimitDecision:
        if self.per_minute <= 0:
            return LimitDecision(True)
        now = self.clock()
        window = int(now // WINDOW_S)
        address = client_address(request, self.trusted_hops)
        count = await self.store.incr(f"{PREFIX}:rate:{address}:{window}", WINDOW_S + 10)
        if count <= self.per_minute:
            return LimitDecision(True)
        retry = max(1, int((window + 1) * WINDOW_S - now) + 1)
        return LimitDecision(
            False,
            f"rate limit reached: {self.per_minute} routes per minute; retry in {retry} s",
            retry,
        )

    async def over_budget(self) -> bool:
        if self.daily_budget_usd <= 0:
            return False
        return await self.store.total(self._day_key()) >= self.daily_budget_usd

    def budget_message(self) -> str:
        return (
            f"the demo's daily spending cap (${self.daily_budget_usd:.2f}) is reached; "
            "cached answers are still served and the cap resets at 00:00 UTC"
        )

    async def record(self, cost_usd: float) -> None:
        if self.daily_budget_usd <= 0 or cost_usd <= 0:
            return
        await self.store.add(self._day_key(), cost_usd, 2 * 24 * 3600)

    async def aclose(self) -> None:
        await self.store.aclose()
