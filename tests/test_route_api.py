from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from neuroroute.api.main import create_app
from neuroroute.config import get_settings
from neuroroute.escalation.ladder import RouterConfigError
from neuroroute.telemetry.store import MemoryTelemetryStore
from neuroroute.types import NodeKind, NodeResult, RouteResult, TelemetryEvent
from tests.conftest import FAKE_KEY


class StubRouter:
    def __init__(self, result: RouteResult | None = None, exc: Exception | None = None):
        self.result = result
        self.exc = exc
        self.calls: list[tuple[str, str]] = []
        self.use_cache: list[bool] = []
        self.cache = None

    async def route(self, query, mode="balanced", attachments=None, *, use_cache=True):
        self.calls.append((query, mode))
        self.use_cache.append(use_cache)
        self.attachments = attachments or []
        if self.exc:
            raise self.exc
        assert self.result is not None
        return self.result.model_copy(update={"mode": mode})


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.chdir("/")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def ok_result() -> RouteResult:
    node = NodeResult(node_id="t1_s1", kind=NodeKind.LLM, model="openai:m", output="4",
                      cost_usd=0.0001, latency_ms=12.0)  # fmt: skip
    return RouteResult(answer="4", path=["t1_s1"], nodes=[node], confidence=0.9,
                       total_cost_usd=0.0001)  # fmt: skip


def client(router: StubRouter) -> TestClient:
    return TestClient(create_app(router=router, store=MemoryTelemetryStore()))


def test_route_success() -> None:
    router = StubRouter(ok_result())
    response = client(router).post("/route", json={"query": "What is 2+2?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "4" and body["mode"] == "balanced"
    assert body["nodes"][0]["cost_usd"] > 0 and body["nodes"][0]["latency_ms"] > 0
    assert router.calls == [("What is 2+2?", "balanced")]
    assert FAKE_KEY not in response.text


def test_route_passes_mode() -> None:
    router = StubRouter(ok_result())
    assert (
        client(router).post("/route", json={"query": "hi", "mode": "best"}).json()["mode"] == "best"
    )


def test_route_passes_use_cache() -> None:
    router = StubRouter(ok_result())
    client(router).post("/route", json={"query": "hi"})
    client(router).post("/route", json={"query": "hi", "use_cache": False})
    assert router.use_cache == [True, False]


@pytest.mark.parametrize(
    "payload",
    [{"query": ""}, {"query": "   "}, {"query": "hi", "mode": "turbo"}, {}],
)
def test_route_rejects_invalid_input(payload: dict) -> None:
    assert client(StubRouter(ok_result())).post("/route", json=payload).status_code == 422


def test_route_missing_tier_model_is_503() -> None:
    router = StubRouter(exc=RouterConfigError("MODEL_TIER1 is not set"))
    response = client(router).post("/route", json={"query": "hi"})
    assert response.status_code == 503
    assert "MODEL_TIER1" in response.json()["detail"]


def test_route_all_failed_is_502() -> None:
    failed = RouteResult(
        answer="", stop_reason="error",
        nodes=[NodeResult(node_id="t1_s1", kind=NodeKind.LLM, error="openai: down")],
    )  # fmt: skip
    response = client(StubRouter(failed)).post("/route", json={"query": "hi"})
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["query_id"] == failed.query_id
    assert detail["errors"] == ["t1_s1: openai: down"]


def test_real_wiring_without_tier_models_is_503() -> None:
    app = create_app(store=MemoryTelemetryStore())
    response = TestClient(app).post("/route", json={"query": "hi"})
    assert response.status_code == 503
    assert "MODEL_TIER1" in response.json()["detail"]


def test_health_reports_telemetry_backend() -> None:
    response = client(StubRouter(ok_result())).get("/health")
    assert response.json()["telemetry"] == "memory"


def test_upload_image_route() -> None:
    router = StubRouter(ok_result())
    response = client(router).post(
        "/route/upload",
        data={"query": "What is the total?", "mode": "cheap"},
        files=[("files", ("receipt.png", b"\x89PNG fake", "image/png"))],
    )
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "cheap"
    assert router.attachments[0].filename == "receipt.png"
    assert router.attachments[0].content_type == "image/png"


def test_upload_too_large_is_413(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_MB", "0.001")
    get_settings.cache_clear()
    response = client(StubRouter(ok_result())).post(
        "/route/upload",
        data={"query": "hi"},
        files=[("files", ("big.png", b"x" * 5000, "image/png"))],
    )
    assert response.status_code == 413


def test_telemetry_recent_returns_recorded_queries() -> None:
    store = MemoryTelemetryStore()
    app = create_app(router=StubRouter(ok_result()), store=store)
    result = ok_result()
    event = TelemetryEvent.from_result(result.query_id, result.nodes[0])
    asyncio.run(store.record_route(result, [event], "What is 2+2?"))
    response = TestClient(app).get("/telemetry/recent", params={"limit": 5})
    assert response.status_code == 200
    body = response.json()
    assert body["backend"] == "memory"
    [row] = body["queries"]
    assert row["query_id"] == result.query_id and row["total_cost_usd"] == 0.0001
    assert row["events"][0]["node_id"] == "t1_s1"
    assert FAKE_KEY not in response.text


@pytest.mark.parametrize("limit", [0, 1000])
def test_telemetry_recent_rejects_bad_limit(limit: int) -> None:
    response = client(StubRouter(ok_result())).get("/telemetry/recent", params={"limit": limit})
    assert response.status_code == 422
