from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from neuroroute.api.main import create_app
from neuroroute.cache.semantic import MemoryCacheBackend, SemanticCache
from neuroroute.telemetry.store import MemoryTelemetryStore
from tests.test_route_api import StubRouter, _env, ok_result  # noqa: F401 - fixture


def setup() -> tuple[TestClient, StubRouter, MemoryTelemetryStore, str]:
    store = MemoryTelemetryStore()
    router = StubRouter(ok_result())
    router.cache = SemanticCache(MemoryCacheBackend(), None)
    result = ok_result().model_copy(update={"path": ["t1_s1", "t1_check"]})
    asyncio.run(store.record_route(result, [], "What is 2+2?"))
    asyncio.run(router.cache.store("What is 2+2?", "balanced", result))
    return TestClient(create_app(router=router, store=store)), router, store, result.query_id


def test_feedback_is_stored_and_listed() -> None:
    client, _, _, query_id = setup()
    response = client.post("/feedback", json={"query_id": query_id, "correct": True,
                                              "comment": "right"})  # fmt: skip
    assert response.status_code == 200
    assert response.json() == {"status": "recorded", "query_id": query_id, "cache_evicted": False}
    [label] = client.get("/feedback").json()["labels"]
    assert label["query_id"] == query_id and label["correct"] is True
    assert label["query"] == "What is 2+2?" and label["tier"] == 1 and label["comment"] == "right"


def test_wrong_answer_evicts_cache_entry() -> None:
    client, router, _, query_id = setup()
    response = client.post("/feedback", json={"query_id": query_id, "correct": False})
    assert response.json()["cache_evicted"] is True
    lookup = asyncio.run(router.cache.lookup("What is 2+2?", "balanced"))
    assert lookup.hit is None


def test_unknown_query_is_404() -> None:
    client, _, _, _ = setup()
    response = client.post("/feedback", json={"query_id": "nope", "correct": True})
    assert response.status_code == 404


def test_feedback_validation() -> None:
    client, _, _, query_id = setup()
    assert client.post("/feedback", json={"query_id": query_id}).status_code == 422
    too_long = {"query_id": query_id, "correct": True, "comment": "x" * 1001}
    assert client.post("/feedback", json=too_long).status_code == 422
    assert client.get("/feedback", params={"limit": 0}).status_code == 422
