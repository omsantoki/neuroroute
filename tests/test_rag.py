from __future__ import annotations

from types import SimpleNamespace

import pytest

from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler, build_messages
from neuroroute.executor.rag import (
    Chunk,
    QdrantRetriever,
    RetrievalHandler,
    chunk_markdown,
    ingest,
    point_id,
)
from neuroroute.executor.runner import RunContext
from neuroroute.planner.graph_builder import build_attempt_graph
from neuroroute.planner.policy import load_policy
from neuroroute.types import ExecutionNode, NodeKind, NodeResult, QueryProfile, TaskType
from tests.conftest import FAKE_KEY
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder


class FakeQdrant:
    """In-memory stand-in for AsyncQdrantClient (only the calls we use)."""

    def __init__(self, fail: bool = False) -> None:
        self.collections: dict[str, dict[str, tuple[list[float], dict]]] = {}
        self.fail = fail

    async def collection_exists(self, name):
        return name in self.collections

    async def delete_collection(self, name):
        self.collections.pop(name, None)
        return True

    async def create_collection(self, name, vectors_config):
        self.collections[name] = {}
        return True

    async def upsert(self, name, points, wait=True):
        for p in points:
            self.collections[name][str(p.id)] = (list(p.vector), dict(p.payload))

    async def query_points(self, name, query, limit, with_payload=True):
        if self.fail:
            raise ConnectionError("qdrant down")
        rows = []
        for vector, payload in self.collections[name].values():
            score = sum(a * b for a, b in zip(vector, query, strict=False))
            rows.append(SimpleNamespace(score=score, payload=payload))
        rows.sort(key=lambda r: -r.score)
        return SimpleNamespace(points=rows[:limit])


CHUNKS = [Chunk("forms.md", "Install python-multipart to receive forms."),
          Chunk("cors.md", "allow_credentials defaults to False.")]  # fmt: skip
VECTORS = {CHUNKS[0].text: [1.0, 0.0], CHUNKS[1].text: [0.0, 1.0],
           "Which package do forms need?": [0.9, 0.1]}  # fmt: skip


async def test_ingest_twice_keeps_each_chunk_once() -> None:
    client, embedder = FakeQdrant(), FakeEmbedder(VECTORS)
    assert (await ingest(CHUNKS, embedder, client, "docs"))[0] == 2
    await ingest(CHUNKS, embedder, client, "docs")
    assert len(client.collections["docs"]) == 2
    assert point_id(CHUNKS[0]) == point_id(Chunk("forms.md", CHUNKS[0].text))


async def test_retriever_returns_ranked_hits_with_scores() -> None:
    client, embedder = FakeQdrant(), FakeEmbedder(VECTORS)
    await ingest(CHUNKS, embedder, client, "docs")
    result = await QdrantRetriever(client, embedder, "docs").search(
        "Which package do forms need?", 2
    )
    assert [h.source for h in result.hits] == ["forms.md", "cors.md"]
    assert result.top_score == pytest.approx(0.9)
    assert result.as_context().startswith("[1] (source: forms.md)")


async def test_handler_reports_top_score_and_cost() -> None:
    client, embedder = FakeQdrant(), FakeEmbedder(VECTORS)
    await ingest(CHUNKS, embedder, client, "docs")
    handler = RetrievalHandler(QdrantRetriever(client, embedder, "docs"), top_k=1)
    node = ExecutionNode(id="rag", kind=NodeKind.RAG)
    result = await handler(node, RunContext("q", "Which package do forms need?"), {})
    assert result.data["top_score"] == pytest.approx(0.9)
    assert len(result.data["hits"]) == 1 and result.cost_usd > 0
    assert result.data["context_label"] == "Documentation excerpts"


def test_chunking_respects_size() -> None:
    chunks = chunk_markdown("# A\n\n" + "word " * 400 + "\n\n## B\n\nshort", "d.md", 500)
    assert all(len(c.text) <= 500 for c in chunks) and chunks[-1].text.startswith("## B")


def test_context_is_injected_before_query() -> None:
    node = ExecutionNode(id="t1_s1", kind=NodeKind.LLM, params={"system_prompt": "SYS"})
    rag = NodeResult(node_id="rag", kind=NodeKind.RAG, output="[1] text",
                     data={"context_label": "Documentation excerpts"})  # fmt: skip
    failed = NodeResult(node_id="web_search", kind=NodeKind.TOOL, error="down")
    messages = build_messages(node, RunContext("q", "question"), {"rag": rag, "web": failed})
    assert [m["role"] for m in messages] == ["system", "system", "user"]
    assert messages[1]["content"] == "Documentation excerpts:\n\n[1] text"
    shared = build_messages(node, RunContext("q", "question", shared={"rag": rag}), {})
    assert "[1] text" in shared[1]["content"]


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                    model_tier2="openai:t2", model_tier3="openai:t3", **kw)  # fmt: skip


def test_graph_with_retrieval_context() -> None:
    profile = QueryProfile(difficulty=2, task_type=TaskType.RETRIEVAL, needs_retrieval=True)
    graph = build_attempt_graph(1, profile, load_policy(), _settings(), ["rag"])
    assert graph.nodes[0].id == "rag" and graph.nodes[0].kind is NodeKind.RAG
    samples = [n for n in graph.nodes if n.kind is NodeKind.LLM]
    assert all(n.depends_on == ["rag"] for n in samples)
    assert "rag" in graph.node("t1_check").depends_on


def _ladder(client: FakeQdrant, t1: list[str], t2: list[str], **settings_kw):
    policy = load_policy()
    adapters = {"openai:t1": FakeAdapter("t1", t1), "openai:t2": FakeAdapter("t2", t2),
                "openai:t3": FakeAdapter("t3", ["t3"])}  # fmt: skip
    embedder = FakeEmbedder(VECTORS, default=[0.9, 0.1])
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters(adapters)),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, embedder),
        NodeKind.RAG: RetrievalHandler(QdrantRetriever(client, embedder, "docs"), top_k=1),
    }
    return EscalationLadder(_settings(**settings_kw), policy, handlers), adapters


DOC_Q = "According to the documentation, which package do forms need?"


async def test_retrieval_runs_once_and_is_reused_on_escalation() -> None:
    client = FakeQdrant()
    await ingest(CHUNKS, FakeEmbedder(VECTORS), client, "docs")
    ladder, adapters = _ladder(client, ["Final answer: 1", "Final answer: 2"],
                               ["python-multipart [1]", "python-multipart"])  # fmt: skip
    result = await ladder.route(DOC_Q)
    assert result.path.count("rag") == 1 and result.path[0] == "rag"
    assert result.escalations == 1
    tier2_messages = adapters["openai:t2"].calls[0]
    assert any("python-multipart to receive forms" in m["content"] for m in tier2_messages)


async def test_vector_store_down_does_not_fail_query() -> None:
    ladder, _ = _ladder(FakeQdrant(fail=True), ["python-multipart", "python-multipart"], ["x"])
    result = await ladder.route(DOC_Q)
    rag = next(n for n in result.nodes if n.node_id == "rag")
    assert rag.error and "qdrant down" in rag.error
    assert result.answer == "python-multipart" and result.stop_reason == "confident"


async def test_rag_disabled_adds_no_node() -> None:
    ladder, _ = _ladder(FakeQdrant(), ["a", "a"], ["b"], rag_enabled=False)
    assert "rag" not in (await ladder.route(DOC_Q)).path
