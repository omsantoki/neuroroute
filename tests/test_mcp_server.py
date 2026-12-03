from __future__ import annotations

import json

import httpx
from mcp import Client

from neuroroute.mcp_server import build_server, summarize

ROUTED = {
    "query_id": "q1", "answer": "4", "mode": "cheap", "total_cost_usd": 0.00002,
    "total_latency_ms": 900.0, "confidence": 0.95, "escalations": 0,
    "stop_reason": "confident", "path": ["t1_s1", "t1_check"], "cache_hit": False,
    "nodes": [{"node_id": "t1_s1"}],
}  # fmt: skip


def api(status: int = 200, body: dict | None = None) -> tuple[httpx.MockTransport, list]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body if body is not None else ROUTED)

    return httpx.MockTransport(handler), seen


async def test_tool_is_listed() -> None:
    transport, _ = api()
    async with Client(build_server("http://api", transport=transport)) as client:
        tools = (await client.list_tools()).tools
    [tool] = tools
    assert tool.name == "route_query"
    assert set(tool.input_schema["properties"]) == {"query", "mode"}


async def test_route_query_calls_the_api() -> None:
    transport, seen = api()
    async with Client(build_server("http://api", transport=transport)) as client:
        result = await client.call_tool("route_query", {"query": "What is 2+2?", "mode": "cheap"})
    assert not result.is_error
    assert json.loads(seen[0].content) == {"query": "What is 2+2?", "mode": "cheap"}
    assert seen[0].url == "http://api/route"
    data = result.structured_content
    if data is not None and "result" in data and "answer" not in data:
        data = data["result"]
    assert data == summarize(ROUTED) and data["answer"] == "4" and "nodes" not in data


async def test_api_error_is_a_tool_error() -> None:
    transport, _ = api(503, {"detail": "MODEL_TIER1 is not set"})
    async with Client(build_server("http://api", transport=transport)) as client:
        result = await client.call_tool("route_query", {"query": "hi"})
    assert result.is_error
    assert "503" in result.content[0].text and "MODEL_TIER1" in result.content[0].text


async def test_unreachable_api_names_the_address() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    server = build_server("http://down:9", transport=httpx.MockTransport(refuse))
    async with Client(server) as client:
        result = await client.call_tool("route_query", {"query": "hi"})
    assert result.is_error and "http://down:9" in result.content[0].text
