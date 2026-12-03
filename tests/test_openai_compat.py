from __future__ import annotations

import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI, BadRequestError

from neuroroute.analyzer.heuristics import analyze
from neuroroute.api.main import create_app
from neuroroute.api.openai_compat import ChatMessage, build_query, resolve_model
from neuroroute.escalation.ladder import RouterConfigError
from neuroroute.telemetry.store import MemoryTelemetryStore
from neuroroute.types import NodeKind, NodeResult, RouteResult
from tests.test_route_api import StubRouter, _env, ok_result  # noqa: F401 - fixture

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def tokens_result() -> RouteResult:
    nodes = [
        NodeResult(node_id="t1_s1", kind=NodeKind.LLM, tokens_in=30, tokens_out=12),
        NodeResult(node_id="t1_s2", kind=NodeKind.LLM, tokens_in=30, tokens_out=10),
    ]
    return RouteResult(answer="Paris", nodes=nodes, path=["t1_s1", "t1_s2"], confidence=0.9,
                       total_cost_usd=0.00002, escalations=0)  # fmt: skip


def app_client(router: StubRouter) -> TestClient:
    return TestClient(create_app(router=router, store=MemoryTelemetryStore()))


def chat(router: StubRouter, body: dict, **kw) -> httpx.Response:
    return app_client(router).post("/v1/chat/completions", json=body, **kw)


def test_model_names_pick_the_mode() -> None:
    assert resolve_model("neuroroute-cheap") == ("neuroroute-cheap", "cheap")
    assert resolve_model("NeuroRoute-Best") == ("neuroroute-best", "best")
    assert resolve_model("neuroroute") == ("neuroroute", "balanced")
    assert resolve_model("gpt-4o") == ("neuroroute-balanced", "balanced")


def test_completion_shape() -> None:
    router = StubRouter(tokens_result())
    body = {"model": "neuroroute-cheap", "temperature": 0.2, "max_tokens": 50,
            "messages": [{"role": "user", "content": "Capital of France?"}]}  # fmt: skip
    response = chat(router, body)
    assert response.status_code == 200
    data = response.json()
    assert data["object"] == "chat.completion" and data["model"] == "neuroroute-cheap"
    assert data["id"].startswith("chatcmpl-")
    assert data["choices"][0]["message"] == {"role": "assistant", "content": "Paris",
                                             "refusal": None}  # fmt: skip
    assert data["choices"][0]["finish_reason"] == "stop"
    assert data["usage"] == {"prompt_tokens": 60, "completion_tokens": 22, "total_tokens": 82}
    assert data["neuroroute"]["path"] == ["t1_s1", "t1_s2"]
    assert data["neuroroute"]["cache_hit"] is False
    assert router.calls == [("Capital of France?", "cheap")] and router.use_cache == [True]


def test_history_becomes_a_transcript() -> None:
    messages = [
        ChatMessage(role="system", content="Be brief."),
        ChatMessage(role="user", content="Who wrote Hamlet?"),
        ChatMessage(role="assistant", content="Shakespeare."),
        ChatMessage(role="user", content=[{"type": "text", "text": "When was he born?"}]),
    ]
    query, attachments = build_query(messages)
    assert query == (
        "When was he born?\n\nEarlier messages, for context:\nSystem: Be brief.\n"
        "User: Who wrote Hamlet?\nAssistant: Shakespeare."
    )
    profile = analyze(query)  # profiled like the bare question, no web search flagged
    assert profile.task_type == analyze("When was he born?").task_type
    assert profile.needs_tools == []
    assert attachments == []
    assert build_query([ChatMessage(role="user", content="hi")]) == ("hi", [])


def test_data_url_image_becomes_attachment() -> None:
    router = StubRouter(ok_result())
    url = f"data:image/png;base64,{PNG}"
    content = [{"type": "text", "text": "What is in this picture?"},
               {"type": "image_url", "image_url": {"url": url}}]  # fmt: skip
    response = chat(router, {"messages": [{"role": "user", "content": content}]})
    assert response.status_code == 200
    [image] = router.attachments
    assert image.content_type == "image/png" and image.data.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ({"messages": [{"role": "system", "content": "x"}]}, "user message"),
        ({"messages": [{"role": "user", "content": "hi"}], "n": 2}, "n must be 1"),
        ({"messages": [{"role": "user", "content": "hi"}], "tools": [{"type": "function"}]},
         "not supported"),
        ({"messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}]}]},
         "data: URLs"),
        ({"messages": []}, "invalid request"),
        ({"messages": [{"role": "wizard", "content": "hi"}]}, "invalid request"),
    ],
)  # fmt: skip
def test_bad_requests_get_openai_errors(body: dict, fragment: str) -> None:
    response = chat(StubRouter(ok_result()), body)
    assert response.status_code == 400
    error = response.json()["error"]
    assert fragment in error["message"] and error["type"] == "invalid_request_error"


def test_routing_failure_keeps_status_in_openai_format() -> None:
    router = StubRouter(exc=RouterConfigError("MODEL_TIER1 is not set"))
    response = chat(router, {"messages": [{"role": "user", "content": "hi"}]})
    assert response.status_code == 503
    assert "MODEL_TIER1" in response.json()["error"]["message"]


def test_no_cache_header_skips_cache() -> None:
    router = StubRouter(ok_result())
    chat(router, {"messages": [{"role": "user", "content": "hi"}]},
         headers={"Cache-Control": "no-cache"})  # fmt: skip
    assert router.use_cache == [False]


def test_streaming_events() -> None:
    router = StubRouter(tokens_result())
    body = {"messages": [{"role": "user", "content": "hi"}], "stream": True,
            "stream_options": {"include_usage": True}}  # fmt: skip
    response = chat(router, body)
    assert response.headers["content-type"].startswith("text/event-stream")
    lines = [ln[len("data: ") :] for ln in response.text.split("\n\n") if ln]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(ln) for ln in lines[:-1]]
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
    assert "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"]) \
        == "Paris"  # fmt: skip
    assert chunks[2]["choices"][0]["finish_reason"] == "stop"
    assert chunks[3]["usage"]["total_tokens"] == 82


def test_models_endpoint() -> None:
    data = app_client(StubRouter(ok_result())).get("/v1/models").json()
    assert data["object"] == "list"
    assert [m["id"] for m in data["data"]] == [
        "neuroroute", "neuroroute-cheap", "neuroroute-balanced", "neuroroute-best"
    ]  # fmt: skip


# -- the official OpenAI SDK as a drop-in client ---------------------------------


def sdk(router: StubRouter) -> AsyncOpenAI:
    app = create_app(router=router, store=MemoryTelemetryStore())
    transport = httpx.ASGITransport(app=app)
    return AsyncOpenAI(base_url="http://gateway/v1", api_key="unused",
                       http_client=httpx.AsyncClient(transport=transport))  # fmt: skip


async def test_openai_sdk_completion_and_stream() -> None:
    router = StubRouter(tokens_result())
    client = sdk(router)
    completion = await client.chat.completions.create(
        model="neuroroute-best", messages=[{"role": "user", "content": "Capital of France?"}]
    )
    assert completion.choices[0].message.content == "Paris"
    assert completion.usage is not None and completion.usage.total_tokens == 82
    assert router.calls[-1] == ("Capital of France?", "best")

    stream = await client.chat.completions.create(
        model="neuroroute", messages=[{"role": "user", "content": "hi"}], stream=True
    )
    text = "".join([chunk.choices[0].delta.content or "" async for chunk in stream
                    if chunk.choices])  # fmt: skip
    assert text == "Paris"
    models = [m.id async for m in client.models.list()]
    assert "neuroroute-cheap" in models


async def test_openai_sdk_raises_on_bad_request() -> None:
    with pytest.raises(BadRequestError, match="n must be 1"):
        await sdk(StubRouter(ok_result())).chat.completions.create(
            model="neuroroute", messages=[{"role": "user", "content": "hi"}], n=2
        )
