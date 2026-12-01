from __future__ import annotations

import pytest
from pydantic import ValidationError

from neuroroute.types import (
    ExecutionGraph,
    ExecutionNode,
    NodeKind,
    NodeResult,
    QueryProfile,
    RouteResult,
    TelemetryEvent,
)


def _node(nid: str, deps: list[str] | None = None) -> ExecutionNode:
    return ExecutionNode(id=nid, kind=NodeKind.LLM, depends_on=deps or [])


def test_graph_layers_parallel_nodes() -> None:
    g = ExecutionGraph(
        nodes=[_node("rag"), _node("tool"), _node("llm", ["rag", "tool"])], output_node="llm"
    )
    assert g.topological_order() == [["rag", "tool"], ["llm"]]


def test_graph_rejects_unknown_dependency() -> None:
    with pytest.raises(ValidationError, match="unknown"):
        ExecutionGraph(nodes=[_node("a", ["missing"])])


def test_graph_rejects_cycle() -> None:
    with pytest.raises(ValidationError, match="cycle"):
        ExecutionGraph(nodes=[_node("a", ["b"]), _node("b", ["a"])])


def test_graph_rejects_duplicates_and_bad_output() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        ExecutionGraph(nodes=[_node("a"), _node("a")])
    with pytest.raises(ValidationError, match="output"):
        ExecutionGraph(nodes=[_node("a")], output_node="b")


def test_graph_json_roundtrip() -> None:
    g = ExecutionGraph(nodes=[_node("a"), _node("b", ["a"])], output_node="b")
    assert ExecutionGraph.model_validate_json(g.model_dump_json()) == g


def test_profile_difficulty_bounds() -> None:
    assert QueryProfile(difficulty=3).modality == ["text"]
    with pytest.raises(ValidationError):
        QueryProfile(difficulty=6)


def test_telemetry_from_result() -> None:
    result = NodeResult(
        node_id="n1", kind=NodeKind.LLM, model="openai:m", tokens_in=10, tokens_out=5,
        cost_usd=0.001, latency_ms=12.5, confidence=0.9,
    )  # fmt: skip
    event = TelemetryEvent.from_result("q1", result)
    assert (event.query_id, event.node_id, event.tokens_out, event.cost_usd) == (
        "q1", "n1", 5, 0.001,
    )  # fmt: skip
    assert result.ok


def test_route_result_defaults() -> None:
    r = RouteResult(answer="hi")
    assert r.query_id and r.escalations == 0 and r.cache_hit is False
