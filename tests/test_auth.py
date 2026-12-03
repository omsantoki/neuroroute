from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from openai import AsyncOpenAI, AuthenticationError

from dashboard import data
from neuroroute.api.auth import client_headers
from neuroroute.api.main import create_app
from neuroroute.config import get_settings
from neuroroute.mcp_server import build_server
from neuroroute.telemetry.store import MemoryTelemetryStore
from tests.test_route_api import StubRouter, _env, ok_result  # noqa: F401 - fixture

KEY = "gateway-test-key-not-real"
CHAT = {"messages": [{"role": "user", "content": "hi"}]}


@pytest.fixture
def keyed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_API_KEY", KEY)
    get_settings.cache_clear()


def app_client(router: StubRouter | None = None) -> TestClient:
    return TestClient(create_app(router=router or StubRouter(ok_result()),
                                 store=MemoryTelemetryStore()))  # fmt: skip


def test_open_gateway_without_a_configured_key() -> None:
    assert app_client().post("/route", json={"query": "hi"}).status_code == 200


def test_missing_or_wrong_key_is_rejected(keyed) -> None:
    router = StubRouter(ok_result())
    client = app_client(router)
    missing = client.post("/route", json={"query": "hi"})
    wrong = client.post("/route", json={"query": "hi"}, headers={"Authorization": "Bearer nope"})
    assert missing.status_code == wrong.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    assert "nope" not in wrong.text and KEY not in wrong.text
    assert router.calls == []  # nothing was routed
    for path in ("/telemetry/recent", "/feedback"):
        assert client.get(path).status_code == 401


def test_bearer_and_x_api_key_are_accepted(keyed) -> None:
    client = app_client()
    bearer = client.post("/route", json={"query": "hi"}, headers={"Authorization": f"Bearer {KEY}"})
    header = client.post("/route", json={"query": "hi"}, headers={"X-API-Key": KEY})
    assert bearer.status_code == header.status_code == 200


def test_health_and_docs_stay_open(keyed) -> None:
    client = app_client()
    assert client.get("/health").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_openai_paths_use_openai_error_format(keyed) -> None:
    response = app_client().post("/v1/chat/completions", json=CHAT)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"


async def test_openai_sdk_with_and_without_the_key(keyed) -> None:
    app = create_app(router=StubRouter(ok_result()), store=MemoryTelemetryStore())

    def sdk(key: str) -> AsyncOpenAI:
        transport = httpx.ASGITransport(app=app)
        return AsyncOpenAI(base_url="http://gateway/v1", api_key=key,
                           http_client=httpx.AsyncClient(transport=transport))  # fmt: skip

    reply = await sdk(KEY).chat.completions.create(model="neuroroute", messages=CHAT["messages"])
    assert reply.choices[0].message.content == "4"
    with pytest.raises(AuthenticationError):
        await sdk("wrong").chat.completions.create(model="neuroroute", messages=CHAT["messages"])


def test_client_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    assert client_headers() == {}
    monkeypatch.setenv("GATEWAY_API_KEY", KEY)
    assert client_headers() == {"Authorization": f"Bearer {KEY}"}
    assert client_headers("  ") == {}


def test_dashboard_sends_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_API_KEY", KEY)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "ok"})

    data.ApiClient("http://api", transport=httpx.MockTransport(handler)).health()
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"


async def test_mcp_server_sends_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_API_KEY", KEY)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"answer": "4", "path": []})

    server = build_server("http://api", transport=httpx.MockTransport(handler))
    async with Client(server) as client:
        await client.call_tool("route_query", {"query": "2+2?"})
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
