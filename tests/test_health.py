from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from neuroroute.api.main import create_app
from neuroroute.config import get_settings
from tests.conftest import FAKE_KEY


def test_health(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("MODEL_TIER1", "openai:tier1-model")
    monkeypatch.chdir("/")  # make sure no project .env is picked up
    get_settings.cache_clear()
    try:
        response = TestClient(create_app()).get("/health")
    finally:
        get_settings.cache_clear()
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["models"]["tier1"] == "openai:tier1-model"
    thresholds = body["thresholds"]
    assert set(thresholds) >= {"cheap", "balanced", "best"}
    assert all(0 <= v <= 1 for v in thresholds.values())
    assert thresholds["cheap"] <= thresholds["balanced"] <= thresholds["best"]
    assert FAKE_KEY not in response.text
