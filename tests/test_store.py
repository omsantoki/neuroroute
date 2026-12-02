from __future__ import annotations

from neuroroute.config import Settings
from neuroroute.telemetry.store import (
    MemoryTelemetryStore,
    PostgresTelemetryStore,
    async_database_url,
    attach_events,
    create_store,
    metadata,
)
from neuroroute.types import NodeKind, NodeResult, QueryProfile, RouteResult, TelemetryEvent
from tests.conftest import FAKE_KEY


def sample() -> tuple[RouteResult, list[TelemetryEvent]]:
    result = RouteResult(
        answer="Paris", profile=QueryProfile(difficulty=1), path=["t1_s1", "t1_s2", "t1_check"]
    )
    events = [
        TelemetryEvent.from_result(
            result.query_id, NodeResult(node_id=n, kind=NodeKind.LLM, cost_usd=0.001)
        )
        for n in result.path
    ]
    return result, events


async def test_memory_store_records_route() -> None:
    store = MemoryTelemetryStore()
    result, events = sample()
    await store.record_route(result, events, "capital of France?")
    assert len(store.events) == 3
    assert {e["query_id"] for e in store.events} == {result.query_id}
    assert store.events[0]["kind"] == "llm"
    assert store.queries[0]["query"] == "capital of France?"
    assert store.queries[0]["path"] == result.path


async def test_memory_store_is_bounded() -> None:
    store = MemoryTelemetryStore(max_queries=2)
    for _ in range(3):
        result, events = sample()
        await store.record_route(result, events, "q")
    assert len(store.queries) == 2
    assert len(store.events) == 6


async def test_unreachable_database_falls_back_to_memory() -> None:
    settings = Settings(
        _env_file=None,
        openai_api_key=FAKE_KEY,
        database_url="postgresql+asyncpg://u:p@127.0.0.1:1/none",
    )
    store = await create_store(settings, timeout_s=3)
    assert store.backend == "memory"


def test_tables_defined() -> None:
    assert {"telemetry_events", "route_queries"} <= set(metadata.tables)


def test_async_url_normalization() -> None:
    assert async_database_url("postgresql://a@h/db") == "postgresql+asyncpg://a@h/db"
    assert async_database_url("postgres://a@h/db") == "postgresql+asyncpg://a@h/db"
    assert async_database_url("postgresql+asyncpg://a@h/db") == "postgresql+asyncpg://a@h/db"


def test_postgres_store_reports_backend() -> None:
    assert PostgresTelemetryStore("postgresql://x@h/db").backend == "postgres"


async def test_memory_store_recent_newest_first_with_events() -> None:
    store = MemoryTelemetryStore()
    recorded = []
    for query in ("one", "two", "three"):
        result, events = sample()
        await store.record_route(result, events, query)
        recorded.append(result.query_id)
    rows = await store.recent(2)
    assert [r["query"] for r in rows] == ["three", "two"]
    assert [r["query_id"] for r in rows] == recorded[:0:-1]
    for row in rows:
        assert [e["node_id"] for e in row["events"]] == ["t1_s1", "t1_s2", "t1_check"]
        assert {e["query_id"] for e in row["events"]} == {row["query_id"]}


async def test_memory_store_recent_does_not_leak_internal_rows() -> None:
    store = MemoryTelemetryStore()
    result, events = sample()
    await store.record_route(result, events, "q")
    rows = await store.recent(10)
    rows[0]["events"].clear()
    rows[0]["query"] = "changed"
    assert store.queries[0]["query"] == "q" and "events" not in store.queries[0]
    assert await store.recent(0) == []


def test_attach_events_ignores_unknown_queries() -> None:
    queries = [{"query_id": "a"}]
    events = [{"query_id": "a", "node_id": "x"}, {"query_id": "b", "node_id": "y"}]
    assert attach_events(queries, events)[0]["events"] == [{"query_id": "a", "node_id": "x"}]
