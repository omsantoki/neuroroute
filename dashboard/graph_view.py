"""The execution graph a routed query actually took, as data and as a plotly figure.

Nodes come from the RouteResult JSON: conversion nodes (vision/audio/PDF) first,
then every attempt's graph. Escalation edges join one attempt's output node to the
next attempt's samples. Color encodes one thing, the node's role.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import plotly.graph_objects as go

Role = Literal["answer", "escalated", "context"]
EdgeKind = Literal["flow", "escalation"]

# Categorical slots 1-3 of the reference palette (validated all-pairs, light mode).
ROLE_COLORS: dict[Role, str] = {"answer": "#257de0", "escalated": "#f47230", "context": "#00b894"}
ROLE_NAMES: dict[Role, str] = {
    "answer": "Answering attempt",
    "escalated": "Escalated from",
    "context": "Context / conversion",
}
EDGE_COLOR = "#b5b5b5"
TEXT = "#191919"
TEXT_SECONDARY = "#666666"
FONT = dict(family="Inter, system-ui, -apple-system, Segoe UI, sans-serif", size=12, color=TEXT)
CONTEXT_KINDS = {"rag", "tool", "vision", "audio"}


@dataclass
class DagNode:
    id: str
    kind: str
    role: Role
    attempt: int | None = None  # index into RouteResult.attempts; None for conversion nodes
    tier: int | None = None
    model: str = ""
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    confidence: float | None = None
    error: str | None = None
    executed: bool = True
    layer: int = 0
    row: float = 0.0


@dataclass
class DagEdge:
    source: str
    target: str
    kind: EdgeKind = "flow"


@dataclass
class RouteDag:
    nodes: list[DagNode] = field(default_factory=list)
    edges: list[DagEdge] = field(default_factory=list)

    def node(self, node_id: str) -> DagNode:
        for node in self.nodes:
            if node.id == node_id:
                return node
        raise KeyError(node_id)


def answering_attempt(result: dict[str, Any]) -> int | None:
    """Index of the attempt whose answer was returned (the last usable one)."""
    if result.get("stop_reason") == "error":
        return None
    usable = [
        i for i, a in enumerate(result.get("attempts", []))
        if not a.get("error") and str(a.get("answer", "")).strip()
    ]  # fmt: skip
    return usable[-1] if usable else None


def _output_node(graph: dict[str, Any]) -> str | None:
    if graph.get("output_node"):
        return graph["output_node"]
    nodes = graph.get("nodes") or []
    return nodes[-1]["id"] if nodes else None


def build_route_dag(result: dict[str, Any]) -> RouteDag:
    """Turn a RouteResult (as JSON) into nodes, edges and a layered layout."""
    executed = {n["node_id"]: n for n in result.get("nodes", [])}
    attempts = result.get("attempts", [])
    answer_index = answering_attempt(result)
    dag = RouteDag()
    in_attempts = {nid for a in attempts for nid in (n["id"] for n in a["graph"]["nodes"])}

    def add(node_id: str, kind: str, role: Role, **extra: Any) -> None:
        run = executed.get(node_id)
        planned_model = extra.pop("model", "")
        dag.nodes.append(DagNode(
            id=node_id, kind=kind, role=role, executed=run is not None,
            model=(run or {}).get("model") or planned_model or "",
            cost_usd=(run or {}).get("cost_usd", 0.0),
            latency_ms=(run or {}).get("latency_ms", 0.0),
            confidence=(run or {}).get("confidence"),
            error=(run or {}).get("error"),
            **extra,
        ))  # fmt: skip

    # Before the attempts: attachment conversion, then the learned router (it reads the
    # converted text), then the first attempt.
    pre = [nid for nid in result.get("path", []) if nid not in in_attempts]
    kinds = {nid: executed.get(nid, {}).get("kind", "tool") for nid in pre}
    conversion = [nid for nid in pre if kinds[nid] != "router"]
    routers = [nid for nid in pre if kinds[nid] == "router"]
    for node_id in [*conversion, *routers]:
        add(node_id, kinds[node_id], "context")
    for router in routers:
        dag.edges.extend(DagEdge(c, router) for c in conversion)
    entry = routers or conversion

    previous_output: str | None = None
    for index, attempt in enumerate(attempts):
        graph = attempt["graph"]
        role: Role = "answer" if index == answer_index else "escalated"
        for node in graph["nodes"]:
            node_role: Role = "context" if node["kind"] in CONTEXT_KINDS else role
            add(node["id"], node["kind"], node_role, attempt=index,
                tier=node.get("tier"), model=node.get("model") or "")  # fmt: skip
            for dep in node.get("depends_on", []):
                dag.edges.append(DagEdge(dep, node["id"]))
            if not node.get("depends_on"):
                if index == 0:
                    dag.edges.extend(DagEdge(c, node["id"]) for c in entry)
                elif previous_output is not None:
                    dag.edges.append(DagEdge(previous_output, node["id"], "escalation"))
        previous_output = _output_node(graph)

    _layout(dag)
    return dag


def _layout(dag: RouteDag) -> None:
    """Layer = longest path from a root; rows are centered within each layer."""
    incoming: dict[str, list[str]] = {n.id: [] for n in dag.nodes}
    for edge in dag.edges:
        if edge.target in incoming and edge.source in incoming:
            incoming[edge.target].append(edge.source)
    depth: dict[str, int] = {}

    def layer_of(node_id: str, seen: frozenset[str] = frozenset()) -> int:
        if node_id in depth:
            return depth[node_id]
        if node_id in seen:  # defensive: graphs are DAGs
            return 0
        parents = incoming[node_id]
        value = 1 + max((layer_of(p, seen | {node_id}) for p in parents), default=-1)
        depth[node_id] = value
        return value

    layers: dict[int, list[DagNode]] = {}
    for node in dag.nodes:
        node.layer = layer_of(node.id)
        layers.setdefault(node.layer, []).append(node)
    for members in layers.values():
        offset = (len(members) - 1) / 2
        for i, node in enumerate(members):
            node.row = offset - i


def _hover(node: DagNode) -> str:
    lines = [f"<b>{node.id}</b> ({node.kind})"]
    if node.model:
        lines.append(f"model: {node.model}")
    if not node.executed:
        lines.append("not run (deadline or earlier failure)")
    else:
        lines.append(f"cost: ${node.cost_usd:.6f} · latency: {node.latency_ms:,.0f} ms")
        if node.confidence is not None:
            lines.append(f"confidence: {node.confidence:.2f}")
    if node.error:
        lines.append(f"error: {node.error[:160]}")
    return "<br>".join(lines)


def dag_figure(dag: RouteDag) -> go.Figure:
    """Layered left-to-right drawing; escalation edges are dashed and orange."""
    positions = {n.id: (n.layer, n.row) for n in dag.nodes}
    fig = go.Figure()
    for kind, color, dash, width in (
        ("flow", EDGE_COLOR, "solid", 1.5),
        ("escalation", ROLE_COLORS["escalated"], "dash", 2.0),
    ):
        xs: list[float | None] = []
        ys: list[float | None] = []
        for edge in dag.edges:
            if edge.kind != kind or edge.source not in positions or edge.target not in positions:
                continue
            (x0, y0), (x1, y1) = positions[edge.source], positions[edge.target]
            xs += [x0, x1, None]
            ys += [y0, y1, None]
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines", hoverinfo="skip",
            line=dict(color=color, width=width, dash=dash),
            name="Escalation" if kind == "escalation" else "Data flow",
            showlegend=kind == "escalation" and bool(xs),
        ))  # fmt: skip
    for role, color in ROLE_COLORS.items():
        members = [n for n in dag.nodes if n.role == role]
        if not members:
            continue
        fig.add_trace(go.Scatter(
            x=[n.layer for n in members], y=[n.row for n in members],
            mode="markers+text", name=ROLE_NAMES[role],
            text=[f"{n.id}<br><span style='color:{TEXT_SECONDARY}'>{n.kind}</span>"
                  for n in members],
            textposition="bottom center", textfont=dict(size=11, color=TEXT),
            marker=dict(
                size=22, color=[color if n.executed else "#ffffff" for n in members],
                symbol=["x" if n.error else "circle" for n in members],
                line=dict(color=[("#ffffff" if n.executed else color) for n in members], width=2),
            ),
            hovertext=[_hover(n) for n in members], hoverinfo="text",
        ))  # fmt: skip
    width = max((n.layer for n in dag.nodes), default=0)
    tallest = max((sum(1 for m in dag.nodes if m.layer == n.layer) for n in dag.nodes), default=1)
    fig.update_xaxes(visible=False, range=[-0.6, width + 0.6])
    fig.update_yaxes(visible=False, range=[-tallest / 2 - 0.6, tallest / 2 + 0.3])
    fig.update_layout(
        height=max(260, 110 * tallest + 80), font=FONT,
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
        margin=dict(l=16, r=16, t=40, b=16),
        legend=dict(orientation="h", x=0, y=1.12, title=None),
        hoverlabel=dict(font=FONT, bgcolor="#ffffff"),
    )  # fmt: skip
    return fig
