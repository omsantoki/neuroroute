from __future__ import annotations

import time

import httpx
import pytest

from neuroroute.config import Settings
from neuroroute.escalation.ladder import EscalationLadder
from neuroroute.executor.nodes import LLMNodeHandler, SelfConsistencyHandler
from neuroroute.executor.runner import RunContext
from neuroroute.executor.tools import ToolHandler
from neuroroute.executor.tools.calculator import calculate, evaluate_number
from neuroroute.executor.tools.code_runner import run_python
from neuroroute.executor.tools.pdf_text import PdfTextError, extract_pdf_text
from neuroroute.executor.tools.web_search import (
    TavilySearch,
    WebSearchError,
    WikipediaSearch,
    format_results,
)
from neuroroute.planner.policy import load_policy
from neuroroute.types import Attachment, ExecutionNode, NodeKind
from tests.conftest import FAKE_KEY
from tests.fakes import FakeAdapter, FakeAdapters, FakeEmbedder, make_pdf


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("calculate 15% of 240", "36"),
        ("Solve x^2 - 5x + 6 = 0", "2, 3"),
        ("Find y if 3y - 4 = 11", "5"),
        ("What is 6 times 7?", "42"),
        ("What is 7 divided by 2?", "3.5"),
        ("What is 1,250 + 3.5 * 2?", "1257"),
    ],
)
def test_calculator(text: str, value: str) -> None:
    result = calculate(text)
    assert result is not None and result.value == value


def test_calculator_ignores_plain_text() -> None:
    assert calculate("Who wrote Hamlet?") is None
    assert calculate("A shop sells pens at 3 for $2.") is None


def test_calculator_skips_comparisons() -> None:
    assert calculate("Which is larger, 2^10 or 10^3?") is None
    assert calculate("Which is larger, 10^3 or 2^10?") is None
    assert calculate("What is 2^10 - 10^3?").value == "24"
    assert calculate("What is 7*8? Just 7*8.").value == "56"


@pytest.mark.parametrize(
    "text", ["What is 9^9^9?", "What is 10^10001?", "What is 0.5^100000?", "Solve x^1000 = 1"]
)
def test_calculator_refuses_oversized_powers(text: str) -> None:
    started = time.perf_counter()
    assert calculate(text) is None
    assert time.perf_counter() - started < 2


def test_calculator_keeps_ordinary_powers() -> None:
    assert calculate("What is (2^3)^4?").value == "4096"
    assert calculate("What is 2^1000?").value.startswith("107150860718")
    assert evaluate_number("2^(-3)") == 0.125


def test_evaluate_number() -> None:
    assert evaluate_number("9 × 2") == 18
    assert evaluate_number("x + 1") is None
    assert evaluate_number("9^9^9") is None


async def test_sandbox_runs_and_reports_errors() -> None:
    assert (await run_python("print(1 + 1)")).ok
    failed = await run_python("assert 1 == 2, 'nope'")
    assert not failed.ok and "AssertionError: nope" in failed.error


async def test_sandbox_blocks_network() -> None:
    result = await run_python("import socket\nsocket.create_connection(('1.1.1.1', 80), 2)")
    assert not result.ok and "network access is disabled" in result.error


async def test_sandbox_timeout() -> None:
    result = await run_python("while True:\n    pass", timeout_s=1)
    assert result.timed_out and result.detail == "timeout"


async def test_sandbox_has_no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-must-not-leak")
    assert (await run_python("import os\nassert 'OPENAI_API_KEY' not in os.environ")).ok


async def test_web_search_parses_results_and_hides_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert b"secret-key" in request.content
        return httpx.Response(200, json={"results": [{"title": "T", "url": "u", "content": "c"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    results = await TavilySearch("secret-key", client=client).search("latest news")
    assert results == [{"title": "T", "url": "u", "content": "c"}]
    assert format_results(results).startswith("[1] T (u)")

    failing = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(WebSearchError) as info:
        await TavilySearch("secret-key", client=failing).search("q")
    assert "secret-key" not in str(info.value)


async def test_tool_handler_calculator_and_support() -> None:
    handler = ToolHandler()
    assert handler.supports("calculator") and not handler.supports("web_search")
    node = ExecutionNode(id="calculator", kind=NodeKind.TOOL, params={"tool": "calculator"})
    result = await handler(node, RunContext("q", "calculate 15% of 240"), {})
    assert result.output == "Calculator: 15% of 240 = 36" and result.data["numeric"] == 36


def _ladder(tool_handler: ToolHandler, replies: list[str]) -> tuple[EscalationLadder, FakeAdapter]:
    policy = load_policy()
    t1 = FakeAdapter("t1", replies)
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_tier2="openai:t2", model_tier3="openai:t3")  # fmt: skip
    handlers = {
        NodeKind.LLM: LLMNodeHandler(FakeAdapters({"openai:t1": t1})),
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, FakeEmbedder()),
        NodeKind.TOOL: tool_handler,
    }
    return EscalationLadder(settings, policy, handlers), t1


async def test_calculator_result_reaches_samples() -> None:
    ladder, t1 = _ladder(ToolHandler(), ["Final answer: 36", "Final answer: 36"])
    result = await ladder.route("calculate 15% of 240")
    assert result.path[0] == "calculator"
    assert any("15% of 240 = 36" in m["content"] for m in t1.calls[0] if m["role"] == "system")


async def test_no_search_provider_means_no_web_node() -> None:
    ladder, _ = _ladder(ToolHandler(web_search=None), ["The news is X", "The news is X"])
    result = await ladder.route("What's the latest news on the Mars mission?")
    assert "web_search" not in result.path


def test_word_problems_get_no_calculator_value() -> None:
    problem = "Two girls each got 1/6 of the 24 liters of water. Then a boy got 6 liters. How many liters were left?"  # noqa: E501
    assert calculate(problem) is None
    assert (
        calculate(
            "A shop gives 20% of 50 students a prize. How many students get no prize at all today?"
        )
        is None
    )  # noqa: E501


async def test_tool_handler_pdf_text() -> None:
    handler = ToolHandler()
    assert handler.supports("pdf_text")
    pdf = Attachment(filename="invoice.pdf", content_type="application/pdf",
                     data=make_pdf("Invoice total 42 EUR"))  # fmt: skip
    node = ExecutionNode(id="pdf_0", kind=NodeKind.TOOL, params={"tool": "pdf_text", "index": 0})
    ctx = RunContext("q", "total?", metadata={"attachments": [pdf]})
    result = await handler(node, ctx, {})
    assert result.output == "Invoice total 42 EUR" and result.cost_usd == 0
    assert result.data == {"tool": "pdf_text", "pages": 1, "label": "PDF text",
                           "filename": "invoice.pdf"}  # fmt: skip


def test_pdf_text_errors_and_truncation() -> None:
    with pytest.raises(PdfTextError, match="no extractable text"):
        extract_pdf_text(make_pdf(""))
    with pytest.raises(PdfTextError, match="unreadable"):
        extract_pdf_text(b"%PDF-1.4 garbage")
    text, pages = extract_pdf_text(make_pdf("A" * 50, "B" * 50), max_chars=60)
    assert pages == 2 and text.endswith("[... truncated]") and len(text) < 80


WIKI_PAGES = {
    "query": {
        "pages": [
            {"index": 2, "title": "Second", "fullurl": "https://en.wikipedia.org/wiki/Second",
             "extract": "Second intro."},
            {"index": 1, "title": "OpenAI", "fullurl": "https://en.wikipedia.org/wiki/OpenAI",
             "extract": "OpenAI is an AI research organisation."},
            {"index": 3, "title": "Empty", "fullurl": "u", "extract": ""},
        ]
    }
}  # fmt: skip


async def test_wikipedia_lookup_sends_only_the_query() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=WIKI_PAGES)

    search = WikipediaSearch(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    results = await search.search("Who is the current CEO of OpenAI?")
    assert [r["title"] for r in results] == ["OpenAI", "Second"]  # by search rank, no empty
    assert results[0]["url"].endswith("/OpenAI")
    params = seen[0].url.params
    assert params["gsrsearch"] == "Who is the current CEO of OpenAI?"
    assert params["generator"] == "search" and seen[0].method == "GET"
    assert search.provider == "wikipedia"


async def test_wikipedia_failure_raises_search_error() -> None:
    failing = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(WebSearchError):
        await WikipediaSearch(client=failing).search("q")


async def test_wikipedia_results_reach_samples() -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=WIKI_PAGES))
    )
    ladder, t1 = _ladder(ToolHandler(WikipediaSearch(client=client)), ["Sam Altman", "Sam Altman"])
    result = await ladder.route("Who is the current CEO of OpenAI?")
    assert result.path[0] == "web_search"
    node = next(n for n in result.nodes if n.node_id == "web_search")
    assert node.data["provider"] == "wikipedia" and node.data["context_label"] == "Wikipedia lookup"
    system = " ".join(m["content"] for m in t1.calls[0] if m["role"] == "system")
    assert "OpenAI is an AI research organisation." in system


def test_fallback_is_wired_without_tavily_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from neuroroute.api.main import build_router
    from neuroroute.telemetry.store import MemoryTelemetryStore

    base = dict(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                model_tier2="openai:t2", model_tier3="openai:t3", rag_enabled=False,
                router_model_path="missing.pkl")  # fmt: skip
    ladder, _ = build_router(Settings(**base), MemoryTelemetryStore())
    assert ladder.handlers[NodeKind.TOOL].web_search.provider == "wikipedia"
    off = Settings(**base, web_search_fallback=False)
    ladder, _ = build_router(off, MemoryTelemetryStore())
    assert ladder.handlers[NodeKind.TOOL].web_search is None
    keyed = Settings(**base, tavily_api_key="tvly-test")
    ladder, _ = build_router(keyed, MemoryTelemetryStore())
    assert ladder.handlers[NodeKind.TOOL].web_search.provider == "tavily"


async def test_failed_lookup_still_answers() -> None:
    failing = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    ladder, _ = _ladder(ToolHandler(WikipediaSearch(client=failing)), ["Sam Altman", "Sam Altman"])
    result = await ladder.route("Who is the current CEO of OpenAI?")
    assert result.answer == "Sam Altman"
    node = next(n for n in result.nodes if n.node_id == "web_search")
    assert node.error


async def test_unsure_factual_skips_tier2_and_looks_up_before_tier3() -> None:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=WIKI_PAGES))
    )
    policy = load_policy()
    t1 = FakeAdapter("t1", ["Central line", "Bakerloo line"])
    t2 = FakeAdapter("t2", ["Victoria line"])
    t3 = FakeAdapter("t3", ["The Jubilee line"])
    settings = Settings(_env_file=None, openai_api_key=FAKE_KEY, model_tier1="openai:t1",
                        model_tier2="openai:t2", model_tier3="openai:t3")  # fmt: skip
    embedder = FakeEmbedder({"Central line": [1.0, 0.0], "Bakerloo line": [0.0, 1.0]})
    handlers = {
        NodeKind.LLM: LLMNodeHandler(
            FakeAdapters({"openai:t1": t1, "openai:t2": t2, "openai:t3": t3})
        ),  # fmt: skip
        NodeKind.VERIFIER: SelfConsistencyHandler(policy.confidence, embedder),
        NodeKind.TOOL: ToolHandler(WikipediaSearch(client=client)),
    }
    ladder = EscalationLadder(settings, policy, handlers)
    result = await ladder.route("Which London Underground line connects with every other line?")
    assert result.profile.task_type.value == "factual"
    assert [a.tier for a in result.attempts] == [1, 3] and t2.calls == []
    assert result.path.index("web_search") > result.path.index("t1_check")
    system = " ".join(m["content"] for m in t3.calls[0] if m["role"] == "system")
    assert "OpenAI is an AI research organisation." in system
    assert result.answer == "The Jubilee line"
