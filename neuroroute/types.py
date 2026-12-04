"""Core Pydantic types shared by the analyzer, planner, executor and API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

Modality = Literal["text", "image", "audio", "pdf"]
RoutingMode = Literal["cheap", "balanced", "best"]
StopReason = Literal["confident", "max_tier", "budget_cost", "budget_latency", "error"]


class TaskType(StrEnum):
    """Coarse task category used for planning."""

    CHAT = "chat"
    FACTUAL = "factual"
    MATH = "math"
    CODE = "code"
    REASONING = "reasoning"
    RETRIEVAL = "retrieval"
    CREATIVE = "creative"
    VISION = "vision"
    AUDIO = "audio"


class NodeKind(StrEnum):
    """What an execution node does."""

    LLM = "llm"
    RAG = "rag"
    TOOL = "tool"
    VISION = "vision"
    AUDIO = "audio"
    VERIFIER = "verifier"
    ROUTER = "router"
    CACHE = "cache"


def _new_id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(UTC)


class Attachment(BaseModel):
    """A file sent with a query (image or audio); converted to text before routing."""

    filename: str
    content_type: str = ""
    data: bytes = Field(repr=False)


class QueryProfile(BaseModel):
    """What the analyzer learned about a query."""

    difficulty: int = Field(ge=1, le=5)
    modality: list[Modality] = Field(default_factory=lambda: ["text"])
    task_type: TaskType = TaskType.CHAT
    needs_retrieval: bool = False
    needs_tools: list[str] = Field(default_factory=list)
    features: dict[str, Any] = Field(default_factory=dict)
    source: Literal["heuristic", "learned", "llm"] = "heuristic"
    # Starting tier chosen by the learned router (or the LLM tie-break); None = policy rules.
    suggested_tier: int | None = Field(default=None, ge=1, le=3)
    # High-stakes request (medical, legal, financial, security advice): verified harder.
    risk: Literal["low", "high"] = "low"
    risk_domains: list[str] = Field(default_factory=list)
    # Typed chat only because nothing matched (not a greeting): planned as a normal request.
    unmatched: bool = False


class ExecutionNode(BaseModel):
    """One step in an execution graph."""

    id: str
    kind: NodeKind
    model: str | None = None
    tier: int | None = Field(default=None, ge=1, le=3)
    params: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class ExecutionGraph(BaseModel):
    """A per-query DAG of execution nodes."""

    nodes: list[ExecutionNode]
    output_node: str | None = None

    @model_validator(mode="after")
    def _check_dag(self) -> ExecutionGraph:
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate node ids in execution graph")
        known = set(ids)
        for node in self.nodes:
            missing = [dep for dep in node.depends_on if dep not in known]
            if missing:
                raise ValueError(f"node '{node.id}' depends on unknown nodes {missing}")
        if self.output_node is not None and self.output_node not in known:
            raise ValueError(f"output node '{self.output_node}' is not in the graph")
        self.topological_order()  # raises on cycles
        return self

    def node(self, node_id: str) -> ExecutionNode:
        for node in self.nodes:
            if node.id == node_id:
                return node
        raise KeyError(node_id)

    def topological_order(self) -> list[list[str]]:
        """Group node ids into layers; nodes in the same layer can run in parallel."""
        remaining = {node.id: set(node.depends_on) for node in self.nodes}
        layers: list[list[str]] = []
        done: set[str] = set()
        while remaining:
            ready = sorted(nid for nid, deps in remaining.items() if deps <= done)
            if not ready:
                raise ValueError("execution graph contains a cycle")
            layers.append(ready)
            done.update(ready)
            for nid in ready:
                del remaining[nid]
        return layers


class NodeResult(BaseModel):
    """Output of running one execution node."""

    node_id: str
    kind: NodeKind
    model: str | None = None
    output: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    confidence: float | None = Field(default=None, ge=0, le=1)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class TelemetryEvent(BaseModel):
    """One record per node execution, persisted by the telemetry store."""

    event_id: str = Field(default_factory=_new_id)
    query_id: str
    node_id: str
    kind: NodeKind
    model: str | None = None
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    confidence: float | None = Field(default=None, ge=0, le=1)
    cache_hit: bool = False
    error: str | None = None
    created_at: datetime = Field(default_factory=_now)

    @classmethod
    def from_result(cls, query_id: str, result: NodeResult) -> TelemetryEvent:
        return cls(
            query_id=query_id,
            node_id=result.node_id,
            kind=result.kind,
            model=result.model,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
            confidence=result.confidence,
            error=result.error,
        )


class AttemptSummary(BaseModel):
    """One rung of the escalation ladder: a tier, its graph and how it scored."""

    tier: int = Field(ge=1, le=3)
    model: str
    graph: ExecutionGraph
    node_ids: list[str] = Field(default_factory=list)
    answer: str = ""
    confidence: float = Field(default=0.0, ge=0, le=1)
    cost_usd: float = Field(default=0.0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    error: str | None = None


class PlanSummary(BaseModel):
    """What the planner decided for a query: where to start, the bar, the budget."""

    rule: str
    start_tier: int = Field(ge=1, le=3)
    max_tier: int = Field(ge=1, le=3)
    threshold: float = Field(ge=0, le=1)
    budget_usd: float = Field(ge=0)
    budget_ms: int = Field(ge=0)
    risk: Literal["low", "high"] = "low"
    verify_all: bool = False
    fast_lane: bool = False


class RouteResult(BaseModel):
    """Final answer returned by the gateway, with the path it took."""

    query_id: str = Field(default_factory=_new_id)
    answer: str
    mode: RoutingMode = "balanced"
    profile: QueryProfile | None = None
    path: list[str] = Field(default_factory=list)
    nodes: list[NodeResult] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0, le=1)
    escalations: int = Field(default=0, ge=0)
    total_cost_usd: float = Field(default=0.0, ge=0)
    total_latency_ms: float = Field(default=0.0, ge=0)
    attempts: list[AttemptSummary] = Field(default_factory=list)
    stop_reason: StopReason = "confident"
    notes: list[str] = Field(default_factory=list)
    cache_hit: bool = False
    cached_from: str | None = None  # query id of the route whose answer was reused
    plan: PlanSummary | None = None  # absent for cache hits
