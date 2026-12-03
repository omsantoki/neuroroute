"""Telemetry persistence: Postgres in production, in-memory as a fallback and for tests."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from neuroroute.config import Settings
from neuroroute.types import RouteResult, TelemetryEvent

logger = logging.getLogger(__name__)

metadata = MetaData()

telemetry_events = Table(
    "telemetry_events",
    metadata,
    Column("event_id", String(64), primary_key=True),
    Column("query_id", String(64), nullable=False, index=True),
    Column("node_id", String(64), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("model", String(128)),
    Column("tokens_in", Integer, nullable=False, default=0),
    Column("tokens_out", Integer, nullable=False, default=0),
    Column("cost_usd", Float, nullable=False, default=0.0),
    Column("latency_ms", Float, nullable=False, default=0.0),
    Column("confidence", Float),
    Column("cache_hit", Boolean, nullable=False, default=False),
    Column("error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

route_queries = Table(
    "route_queries",
    metadata,
    Column("query_id", String(64), primary_key=True),
    Column("query", Text, nullable=False),
    Column("mode", String(16), nullable=False),
    Column("answer", Text, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("escalations", Integer, nullable=False),
    Column("total_cost_usd", Float, nullable=False),
    Column("total_latency_ms", Float, nullable=False),
    Column("stop_reason", String(32), nullable=False),
    Column("path", JSON, nullable=False),
    Column("profile", JSON),
    Column("cache_hit", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

route_feedback = Table(
    "route_feedback",
    metadata,
    Column("feedback_id", String(64), primary_key=True),
    Column("query_id", String(64), nullable=False, index=True),
    Column("correct", Boolean, nullable=False),
    Column("comment", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

_TIER_NODE = re.compile(r"^t([123])_")


def answering_tier(path: list[str]) -> int | None:
    """Tier of the last attempt in a route's path; None when no model attempt ran."""
    tiers = [int(m.group(1)) for node in path if (m := _TIER_NODE.match(node))]
    return tiers[-1] if tiers else None


def feedback_row(query_id: str, correct: bool, comment: str | None) -> dict[str, Any]:
    return {
        "feedback_id": uuid.uuid4().hex,
        "query_id": query_id,
        "correct": correct,
        "comment": comment,
        "created_at": datetime.now(UTC),
    }


def labelled(feedback: dict[str, Any], query: dict[str, Any]) -> dict[str, Any]:
    """A feedback row joined with the routed query it labels."""
    path = list(query.get("path") or [])
    return {
        "query_id": feedback["query_id"],
        "correct": feedback["correct"],
        "comment": feedback["comment"],
        "created_at": feedback["created_at"],
        "query": query["query"],
        "mode": query["mode"],
        "path": path,
        "cache_hit": bool(query.get("cache_hit")),
        "tier": answering_tier(path),
    }


def event_row(event: TelemetryEvent) -> dict[str, Any]:
    row = event.model_dump()
    row["kind"] = event.kind.value
    return row


def route_row(result: RouteResult, query: str) -> dict[str, Any]:
    return {
        "query_id": result.query_id,
        "query": query,
        "mode": result.mode,
        "answer": result.answer,
        "confidence": result.confidence,
        "escalations": result.escalations,
        "total_cost_usd": result.total_cost_usd,
        "total_latency_ms": result.total_latency_ms,
        "stop_reason": result.stop_reason,
        "path": list(result.path),
        "profile": result.profile.model_dump(mode="json") if result.profile else None,
        "cache_hit": result.cache_hit,
        "created_at": datetime.now(UTC),
    }


class TelemetryStore(Protocol):
    backend: str

    async def start(self) -> None: ...

    async def record_route(
        self, result: RouteResult, events: list[TelemetryEvent], query: str
    ) -> None: ...

    async def recent(self, limit: int = 50) -> list[dict[str, Any]]: ...

    async def record_feedback(
        self, query_id: str, correct: bool, comment: str | None = None
    ) -> dict[str, Any] | None: ...

    async def feedback(self, limit: int = 100) -> list[dict[str, Any]]: ...

    async def close(self) -> None: ...


class MemoryTelemetryStore:
    """Keeps rows in process memory. Used when Postgres is unavailable and in tests."""

    backend = "memory"

    def __init__(self, max_queries: int = 1000) -> None:
        self.max_queries = max_queries
        self.events: list[dict[str, Any]] = []
        self.queries: list[dict[str, Any]] = []
        self.labels: list[dict[str, Any]] = []

    async def start(self) -> None:
        return None

    async def record_route(
        self, result: RouteResult, events: list[TelemetryEvent], query: str
    ) -> None:
        self.events.extend(event_row(e) for e in events)
        self.queries.append(route_row(result, query))
        if len(self.queries) > self.max_queries:
            dropped = {q["query_id"] for q in self.queries[: -self.max_queries]}
            self.queries = self.queries[-self.max_queries :]
            self.events = [e for e in self.events if e["query_id"] not in dropped]

    async def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Newest queries first, each with its events under `events`."""
        rows = [dict(q) for q in reversed(self.queries[-limit:])] if limit > 0 else []
        return attach_events(rows, self.events)

    async def record_feedback(
        self, query_id: str, correct: bool, comment: str | None = None
    ) -> dict[str, Any] | None:
        """Store a label; returns the labelled query, or None if it was never recorded."""
        query = next((q for q in self.queries if q["query_id"] == query_id), None)
        if query is not None:
            self.labels.append(feedback_row(query_id, correct, comment))
        return query

    async def feedback(self, limit: int = 100) -> list[dict[str, Any]]:
        """Newest labels first, only the latest one per query."""
        queries = {q["query_id"]: q for q in self.queries}
        rows, seen = [], set()
        for label in reversed(self.labels):
            if label["query_id"] in seen or label["query_id"] not in queries:
                continue
            seen.add(label["query_id"])
            rows.append(labelled(label, queries[label["query_id"]]))
        return rows[: max(limit, 0)]

    async def close(self) -> None:
        return None


def attach_events(
    queries: list[dict[str, Any]], events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Add each query's events (in recorded order) under the `events` key."""
    by_query: dict[str, list[dict[str, Any]]] = {q["query_id"]: [] for q in queries}
    for event in events:
        if event["query_id"] in by_query:
            by_query[event["query_id"]].append(dict(event))
    for query in queries:
        query["events"] = by_query[query["query_id"]]
    return queries


def async_database_url(url: str) -> str:
    """Make sure SQLAlchemy uses the asyncpg driver."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


class PostgresTelemetryStore:
    """Append-only telemetry tables in Postgres, created on start."""

    backend = "postgres"

    def __init__(self, database_url: str, *, connect_timeout_s: float = 3.0) -> None:
        self.database_url = async_database_url(database_url)
        self.connect_timeout_s = connect_timeout_s
        self._engine: AsyncEngine | None = None

    async def start(self) -> None:
        self._engine = create_async_engine(
            self.database_url,
            pool_pre_ping=True,
            connect_args={"timeout": self.connect_timeout_s},
        )
        async with self._engine.begin() as conn:
            await conn.run_sync(metadata.create_all)

    async def record_route(
        self, result: RouteResult, events: list[TelemetryEvent], query: str
    ) -> None:
        if self._engine is None:
            raise RuntimeError("telemetry store is not started")
        try:
            async with self._engine.begin() as conn:
                if events:
                    await conn.execute(insert(telemetry_events), [event_row(e) for e in events])
                await conn.execute(insert(route_queries), [route_row(result, query)])
        except Exception:
            logger.exception("failed to write telemetry for query %s", result.query_id)

    async def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Newest queries first, each with its events under `events`."""
        if self._engine is None:
            raise RuntimeError("telemetry store is not started")
        if limit <= 0:
            return []
        async with self._engine.connect() as conn:
            query_rows = await conn.execute(
                select(route_queries).order_by(route_queries.c.created_at.desc()).limit(limit)
            )
            queries = [dict(row._mapping) for row in query_rows]
            if not queries:
                return []
            event_rows = await conn.execute(
                select(telemetry_events)
                .where(telemetry_events.c.query_id.in_([q["query_id"] for q in queries]))
                .order_by(telemetry_events.c.created_at)
            )
            events = [dict(row._mapping) for row in event_rows]
        return attach_events(queries, events)

    async def record_feedback(
        self, query_id: str, correct: bool, comment: str | None = None
    ) -> dict[str, Any] | None:
        """Store a label; returns the labelled query, or None if it was never recorded."""
        if self._engine is None:
            raise RuntimeError("telemetry store is not started")
        async with self._engine.begin() as conn:
            found = await conn.execute(
                select(route_queries).where(route_queries.c.query_id == query_id)
            )
            row = found.first()
            if row is None:
                return None
            await conn.execute(insert(route_feedback), [feedback_row(query_id, correct, comment)])
        return dict(row._mapping)

    async def feedback(self, limit: int = 100) -> list[dict[str, Any]]:
        """Newest labels first, only the latest one per query."""
        if self._engine is None:
            raise RuntimeError("telemetry store is not started")
        if limit <= 0:
            return []
        latest = (
            select(route_feedback)
            .ext(distinct_on(route_feedback.c.query_id))
            .order_by(route_feedback.c.query_id, route_feedback.c.created_at.desc())
            .subquery()
        )
        stmt = (
            select(latest, route_queries.c.query, route_queries.c.mode,
                   route_queries.c.path, route_queries.c.cache_hit)
            .join(route_queries, route_queries.c.query_id == latest.c.query_id)
            .order_by(latest.c.created_at.desc())
            .limit(limit)
        )  # fmt: skip
        async with self._engine.connect() as conn:
            rows = [dict(r._mapping) for r in await conn.execute(stmt)]
        return [labelled(r, r) for r in rows]

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None


async def create_store(settings: Settings, *, timeout_s: float = 5.0) -> TelemetryStore:
    """Postgres when reachable, otherwise an in-memory store (logged as a warning)."""
    store = PostgresTelemetryStore(settings.database_url)
    try:
        await asyncio.wait_for(store.start(), timeout_s)
    except Exception as exc:
        logger.warning(
            "telemetry database unavailable (%s); using in-memory telemetry", type(exc).__name__
        )
        await store.close()
        fallback = MemoryTelemetryStore()
        await fallback.start()
        return fallback
    return store
