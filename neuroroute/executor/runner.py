"""Async DAG runner: each node starts as soon as its dependencies finish."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from neuroroute.types import ExecutionGraph, ExecutionNode, NodeKind, NodeResult, TelemetryEvent

logger = logging.getLogger(__name__)

DEADLINE_ERROR = "deadline exceeded"


@dataclass
class RunContext:
    """Per-run inputs shared by every node handler."""

    query_id: str
    query: str
    extra_messages: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Results of context nodes (retrieval, tools) from an earlier attempt, reused later.
    shared: dict[str, NodeResult] = field(default_factory=dict)


class NodeHandler(Protocol):
    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult: ...


EventSink = Callable[[TelemetryEvent], Awaitable[None] | None]


class DagRunner:
    """Runs an ExecutionGraph with one handler per node kind."""

    def __init__(
        self, handlers: Mapping[NodeKind, NodeHandler], sink: EventSink | None = None
    ) -> None:
        self.handlers = dict(handlers)
        self.sink = sink

    async def _emit(self, ctx: RunContext, result: NodeResult) -> None:
        if self.sink is None:
            return
        try:
            maybe = self.sink(TelemetryEvent.from_result(ctx.query_id, result))
            if asyncio.iscoroutine(maybe):
                await maybe
        except Exception:  # telemetry must never break a run
            logger.exception("telemetry sink failed for node %s", result.node_id)

    async def _run_node(
        self,
        node: ExecutionNode,
        ctx: RunContext,
        tasks: dict[str, asyncio.Task[NodeResult]],
    ) -> NodeResult:
        deps: dict[str, NodeResult] = {}
        for dep_id in node.depends_on:
            deps[dep_id] = await tasks[dep_id]
        handler = self.handlers.get(node.kind)
        start = time.perf_counter()
        if handler is None:
            result = NodeResult(
                node_id=node.id, kind=node.kind, model=node.model,
                error=f"no handler for node kind '{node.kind.value}'",
            )  # fmt: skip
        else:
            try:
                result = await handler(node, ctx, deps)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                result = NodeResult(
                    node_id=node.id, kind=node.kind, model=node.model,
                    error=f"{type(exc).__name__}: {exc}",
                )  # fmt: skip
        result.latency_ms = (time.perf_counter() - start) * 1000
        await self._emit(ctx, result)
        return result

    async def run(
        self,
        graph: ExecutionGraph,
        ctx: RunContext,
        *,
        deadline_s: float | None = None,
    ) -> dict[str, NodeResult]:
        """Run every node; returns results keyed by node id in graph order.

        Nodes still running when `deadline_s` elapses are cancelled and reported
        with a deadline error.
        """
        tasks: dict[str, asyncio.Task[NodeResult]] = {}
        # Create tasks in topological order so every dependency task exists first.
        for layer in graph.topological_order():
            for node_id in layer:
                node = graph.node(node_id)
                tasks[node_id] = asyncio.create_task(
                    self._run_node(node, ctx, tasks), name=f"node:{node_id}"
                )
        started = time.perf_counter()
        _, pending = await asyncio.wait(tasks.values(), timeout=deadline_s)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        elapsed_ms = (time.perf_counter() - started) * 1000
        results: dict[str, NodeResult] = {}
        for node in graph.nodes:
            task = tasks[node.id]
            if task.cancelled() or task in pending:
                result = NodeResult(
                    node_id=node.id, kind=node.kind, model=node.model,
                    latency_ms=elapsed_ms, error=DEADLINE_ERROR,
                )  # fmt: skip
                await self._emit(ctx, result)
            else:
                result = task.result()
            results[node.id] = result
        return results
