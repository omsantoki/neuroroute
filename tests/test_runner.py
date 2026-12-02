from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping

from neuroroute.executor.runner import DEADLINE_ERROR, DagRunner, RunContext
from neuroroute.types import ExecutionGraph, ExecutionNode, NodeKind, NodeResult, TelemetryEvent


def graph(*nodes: tuple[str, list[str]]) -> ExecutionGraph:
    return ExecutionGraph(
        nodes=[ExecutionNode(id=n, kind=NodeKind.LLM, depends_on=d) for n, d in nodes]
    )


class Recorder:
    def __init__(self, delays: dict[str, float] | None = None, fail: set[str] | None = None):
        self.delays = delays or {}
        self.fail = fail or set()
        self.started: dict[str, float] = {}
        self.finished: dict[str, float] = {}
        self.seen_deps: dict[str, list[str]] = {}

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        self.started[node.id] = time.perf_counter()
        self.seen_deps[node.id] = sorted(deps)
        await asyncio.sleep(self.delays.get(node.id, 0))
        self.finished[node.id] = time.perf_counter()
        if node.id in self.fail:
            raise RuntimeError("boom")
        return NodeResult(node_id=node.id, kind=node.kind, output=node.id, cost_usd=0.001)


CTX = RunContext(query_id="q1", query="hello")


async def test_independent_nodes_run_in_parallel() -> None:
    handler = Recorder({"a": 0.1, "b": 0.1})
    start = time.perf_counter()
    results = await DagRunner({NodeKind.LLM: handler}).run(graph(("a", []), ("b", [])), CTX)
    assert time.perf_counter() - start < 0.18
    assert all(r.ok for r in results.values())


async def test_dependent_node_waits_and_sees_results() -> None:
    handler = Recorder({"a": 0.05})
    await DagRunner({NodeKind.LLM: handler}).run(graph(("a", []), ("b", ["a"])), CTX)
    assert handler.started["b"] >= handler.finished["a"]
    assert handler.seen_deps["b"] == ["a"]


async def test_node_starts_when_its_own_deps_finish() -> None:
    # c depends only on fast a, so it must not wait for slow b.
    handler = Recorder({"a": 0.0, "b": 0.2})
    g = graph(("a", []), ("b", []), ("c", ["a"]))
    await DagRunner({NodeKind.LLM: handler}).run(g, CTX)
    assert handler.finished["c"] < handler.finished["b"]


async def test_failure_is_contained() -> None:
    handler = Recorder(fail={"a"})
    results = await DagRunner({NodeKind.LLM: handler}).run(
        graph(("a", []), ("b", []), ("check", ["a", "b"])), CTX
    )
    assert results["a"].error == "RuntimeError: boom"
    assert results["b"].ok and results["check"].ok
    assert handler.seen_deps["check"] == ["a", "b"]


async def test_deadline_cancels_slow_nodes() -> None:
    events: list[TelemetryEvent] = []
    handler = Recorder({"slow": 1.0})
    start = time.perf_counter()
    results = await DagRunner({NodeKind.LLM: handler}, sink=events.append).run(
        graph(("fast", []), ("slow", []), ("after", ["slow"])), CTX, deadline_s=0.05
    )
    assert time.perf_counter() - start < 0.5
    assert results["fast"].ok
    assert results["slow"].error == DEADLINE_ERROR
    assert results["after"].error == DEADLINE_ERROR
    assert sorted(e.node_id for e in events) == ["after", "fast", "slow"]


async def test_one_event_per_node() -> None:
    events: list[TelemetryEvent] = []
    await DagRunner({NodeKind.LLM: Recorder()}, sink=events.append).run(
        graph(("a", []), ("b", []), ("c", ["a", "b"])), CTX
    )
    assert sorted(e.node_id for e in events) == ["a", "b", "c"]
    assert all(e.query_id == "q1" and e.cost_usd == 0.001 for e in events)


async def test_async_sink_and_sink_errors_are_tolerated() -> None:
    seen: list[str] = []

    async def sink(event: TelemetryEvent) -> None:
        seen.append(event.node_id)
        raise RuntimeError("db down")

    results = await DagRunner({NodeKind.LLM: Recorder()}, sink=sink).run(graph(("a", [])), CTX)
    assert results["a"].ok and seen == ["a"]


async def test_missing_handler_is_an_error_result() -> None:
    results = await DagRunner({}).run(graph(("a", [])), CTX)
    assert "no handler" in (results["a"].error or "")
