from __future__ import annotations

from typing import Any

from dashboard.graph_view import answering_attempt, build_route_dag, dag_figure
from neuroroute.types import (
    AttemptSummary,
    ExecutionGraph,
    ExecutionNode,
    NodeKind,
    NodeResult,
    RouteResult,
)


def attempt_graph(tier: int, context: list[str] | None = None) -> ExecutionGraph:
    pre = [ExecutionNode(id=c, kind=NodeKind.RAG) for c in context or []]
    samples = [
        ExecutionNode(id=f"t{tier}_s{i}", kind=NodeKind.LLM, model=f"openai:m{tier}", tier=tier,
                      depends_on=[c.id for c in pre])
        for i in (1, 2)
    ]  # fmt: skip
    check = ExecutionNode(id=f"t{tier}_check", kind=NodeKind.VERIFIER, tier=tier,
                          depends_on=[*(c.id for c in pre), *(s.id for s in samples)])  # fmt: skip
    return ExecutionGraph(nodes=[*pre, *samples, check], output_node=check.id)


def escalated_result() -> dict[str, Any]:
    g1, g2 = attempt_graph(1, ["rag"]), attempt_graph(2)
    nodes = [NodeResult(node_id="pdf_0", kind=NodeKind.TOOL)]
    nodes += [NodeResult(node_id=n.id, kind=n.kind, model=n.model, cost_usd=0.001, latency_ms=5)
              for n in [*g1.nodes, *g2.nodes]]  # fmt: skip
    result = RouteResult(
        answer="B", path=[n.node_id for n in nodes], nodes=nodes, escalations=1,
        attempts=[
            AttemptSummary(tier=1, model="openai:m1", graph=g1, answer="A", confidence=0.4),
            AttemptSummary(tier=2, model="openai:m2", graph=g2, answer="B", confidence=0.9),
        ],
    )  # fmt: skip
    return result.model_dump(mode="json")


def test_escalated_route_roles_and_edges() -> None:
    dag = build_route_dag(escalated_result())
    assert [n.id for n in dag.nodes][:2] == ["pdf_0", "rag"]
    assert dag.node("pdf_0").role == "context" and dag.node("rag").role == "context"
    assert dag.node("t1_s1").role == "escalated" and dag.node("t1_check").role == "escalated"
    assert dag.node("t2_s1").role == "answer" and dag.node("t2_check").role == "answer"
    escalations = {(e.source, e.target) for e in dag.edges if e.kind == "escalation"}
    assert escalations == {("t1_check", "t2_s1"), ("t1_check", "t2_s2")}
    assert ("pdf_0", "rag") in {(e.source, e.target) for e in dag.edges}
    assert ("rag", "t1_s1") in {(e.source, e.target) for e in dag.edges}


def test_layers_follow_dependencies() -> None:
    dag = build_route_dag(escalated_result())
    layers = {n.id: n.layer for n in dag.nodes}
    assert layers["pdf_0"] == 0 and layers["rag"] == 1
    assert layers["t1_s1"] == layers["t1_s2"] == 2
    assert layers["t1_check"] == 3 and layers["t2_s1"] == 4 and layers["t2_check"] == 5
    rows = sorted(n.row for n in dag.nodes if n.layer == 2)
    assert rows == [-0.5, 0.5]


def test_unexecuted_and_failed_route() -> None:
    result = escalated_result()
    result["nodes"] = [n for n in result["nodes"] if n["node_id"] != "t2_s2"]
    dag = build_route_dag(result)
    assert dag.node("t2_s2").executed is False and dag.node("t2_s1").executed is True
    result["stop_reason"] = "error"
    assert answering_attempt(result) is None
    assert {n.role for n in build_route_dag(result).nodes} == {"context", "escalated"}


def test_figure_has_role_traces_and_dashed_escalation() -> None:
    fig = dag_figure(build_route_dag(escalated_result()))
    names = {t.name for t in fig.data}
    assert {"Answering attempt", "Escalated from", "Context / conversion", "Escalation"} <= names
    escalation = next(t for t in fig.data if t.name == "Escalation")
    assert escalation.line.dash == "dash" and escalation.showlegend


def test_single_attempt_without_escalation() -> None:
    graph = attempt_graph(1)
    nodes = [NodeResult(node_id=n.id, kind=n.kind) for n in graph.nodes]
    result = RouteResult(
        answer="A",
        path=[n.node_id for n in nodes],
        nodes=nodes,
        attempts=[AttemptSummary(tier=1, model="m", graph=graph, answer="A")],
    )
    dag = build_route_dag(result.model_dump(mode="json"))
    assert all(e.kind == "flow" for e in dag.edges)
    assert {n.role for n in dag.nodes} == {"answer"}


def test_router_runs_after_conversion_and_before_first_attempt() -> None:
    result = escalated_result()
    result["path"].insert(1, "router")
    result["nodes"].insert(1, {"node_id": "router", "kind": "router", "cost_usd": 0.0})
    dag = build_route_dag(result)
    edges = {(e.source, e.target) for e in dag.edges}
    assert ("pdf_0", "router") in edges and ("router", "rag") in edges
    assert ("pdf_0", "rag") not in edges
    assert dag.node("router").role == "context"
    assert [dag.node(n).layer for n in ("pdf_0", "router", "rag")] == [0, 1, 2]
