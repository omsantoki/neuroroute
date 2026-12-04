from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from neuroroute.api.limits import (
    FallbackLimitStore,
    MemoryLimitStore,
    UsageLimits,
    client_address,
)
from neuroroute.api.main import build_limits, create_app
from neuroroute.config import Settings, get_settings
from neuroroute.telemetry.store import MemoryTelemetryStore
from tests.conftest import FAKE_KEY
from tests.test_route_api import StubRouter, ok_result


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.chdir("/")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class Clock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def request(peer: str = "10.0.0.9", forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    scope = {"type": "http", "headers": headers, "client": (peer, 1234), "path": "/route"}
    return Request(scope)


class StubCache:
    def __init__(self, hit: bool) -> None:
        self.hit = hit
        self.lookups: list[tuple[str, str]] = []

    async def lookup(self, query: str, mode: str):
        self.lookups.append((query, mode))
        return SimpleNamespace(hit=object() if self.hit else None)


def app_client(router: StubRouter, limits: UsageLimits) -> TestClient:
    return TestClient(create_app(router=router, store=MemoryTelemetryStore(), limits=limits))


# --- client address ---------------------------------------------------------------


def test_client_address_without_hops_is_peer() -> None:
    assert client_address(request(forwarded="1.1.1.1"), 0) == "10.0.0.9"


def test_client_address_behind_two_proxies() -> None:
    # Caddy records the browser, nginx appends Caddy, the API sees nginx as the peer.
    req = request(peer="172.18.0.5", forwarded="203.0.113.7, 172.18.0.4")
    assert client_address(req, 2) == "203.0.113.7"


def test_client_address_ignores_spoofed_prefix() -> None:
    req = request(peer="172.18.0.5", forwarded="6.6.6.6, 203.0.113.7, 172.18.0.4")
    assert client_address(req, 2) == "203.0.113.7"


def test_client_address_short_chain_uses_leftmost() -> None:
    assert client_address(request(peer="10.0.0.9"), 2) == "10.0.0.9"


# --- limits -------------------------------------------------------------------------


def test_rate_limit_counts_per_client_and_window() -> None:
    clock = Clock()
    limits = UsageLimits(MemoryLimitStore(clock), per_minute=2, clock=clock)

    async def run() -> list[bool]:
        a, b = request("1.1.1.1"), request("2.2.2.2")
        out = [(await limits.check_rate(a)).allowed for _ in range(3)]
        out.append((await limits.check_rate(b)).allowed)
        clock.now += 60
        out.append((await limits.check_rate(a)).allowed)
        return out

    assert asyncio.run(run()) == [True, True, False, True, True]


def test_rate_limit_reports_retry_after() -> None:
    clock = Clock(1_800_000_030.0)  # 30 s into a window
    limits = UsageLimits(MemoryLimitStore(clock), per_minute=1, clock=clock)

    async def run():
        await limits.check_rate(request())
        return await limits.check_rate(request())

    decision = asyncio.run(run())
    assert not decision.allowed and decision.retry_after_s == 31


def test_budget_sums_costs_per_day() -> None:
    clock = Clock()
    limits = UsageLimits(MemoryLimitStore(clock), daily_budget_usd=0.01, clock=clock)

    async def run() -> list[bool]:
        out = [await limits.over_budget()]
        await limits.record(0.006)
        out.append(await limits.over_budget())
        await limits.record(0.005)
        out.append(await limits.over_budget())
        clock.now += 24 * 3600  # next UTC day
        out.append(await limits.over_budget())
        return out

    assert asyncio.run(run()) == [False, False, True, False]


def test_limits_off_by_default() -> None:
    limits = build_limits(Settings(_env_file=None, openai_api_key=FAKE_KEY))
    assert not limits.enabled
    assert isinstance(limits.store, MemoryLimitStore)


def test_store_falls_back_to_memory_on_redis_error() -> None:
    class Broken:
        async def incr(self, key, ttl_s):
            raise ConnectionError("down")

        async def add(self, key, amount, ttl_s):
            raise ConnectionError("down")

        async def total(self, key):
            raise ConnectionError("down")

        async def aclose(self):
            raise ConnectionError("down")

    store = FallbackLimitStore(Broken())

    async def run():
        await store.incr("k", 60)
        count = await store.incr("k", 60)
        await store.add("s", 0.5, 60)
        total = await store.total("s")
        await store.aclose()
        return count, total

    assert asyncio.run(run()) == (2, 0.5)


# --- API ----------------------------------------------------------------------------


def test_api_rate_limit_returns_429_without_routing() -> None:
    router = StubRouter(ok_result())
    client = app_client(router, UsageLimits(MemoryLimitStore(), per_minute=1))
    assert client.post("/route", json={"query": "hi"}).status_code == 200
    response = client.post("/route", json={"query": "hi"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert len(router.calls) == 1


def test_api_rate_limit_applies_to_openai_endpoint() -> None:
    router = StubRouter(ok_result())
    client = app_client(router, UsageLimits(MemoryLimitStore(), per_minute=1))
    body = {"model": "neuroroute-balanced", "messages": [{"role": "user", "content": "hi"}]}
    assert client.post("/v1/chat/completions", json=body).status_code == 200
    response = client.post("/v1/chat/completions", json=body)
    assert response.status_code == 429
    assert "rate limit" in response.json()["error"]["message"]


def test_api_health_and_telemetry_are_not_limited() -> None:
    client = app_client(StubRouter(ok_result()), UsageLimits(MemoryLimitStore(), per_minute=1))
    for _ in range(3):
        assert client.get("/health").status_code == 200
        assert client.get("/telemetry/recent").status_code == 200


def test_api_records_spend_and_blocks_uncached_over_cap() -> None:
    router = StubRouter(ok_result())  # costs 0.0001 per route
    router.cache = StubCache(hit=False)
    limits = UsageLimits(MemoryLimitStore(), daily_budget_usd=0.0001)
    client = app_client(router, limits)
    assert client.post("/route", json={"query": "first"}).status_code == 200
    response = client.post("/route", json={"query": "second"})
    assert response.status_code == 429
    assert "resets at 00:00 UTC" in response.json()["detail"]
    assert router.calls == [("first", "balanced")]


def test_api_serves_cached_answers_over_cap() -> None:
    router = StubRouter(ok_result())
    router.cache = StubCache(hit=True)
    limits = UsageLimits(MemoryLimitStore(), daily_budget_usd=0.0001)
    client = app_client(router, limits)
    asyncio.run(limits.record(1.0))
    assert client.post("/route", json={"query": "cached"}).status_code == 200
    assert router.cache.lookups == [("cached", "balanced")]


def test_api_over_cap_with_cache_disabled_is_refused() -> None:
    router = StubRouter(ok_result())
    router.cache = StubCache(hit=True)
    limits = UsageLimits(MemoryLimitStore(), daily_budget_usd=0.0001)
    asyncio.run(limits.record(1.0))
    response = app_client(router, limits).post("/route", json={"query": "q", "use_cache": False})
    assert response.status_code == 429 and router.calls == []
