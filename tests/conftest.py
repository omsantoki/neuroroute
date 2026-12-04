"""Shared fixtures. Tests never read the real `.env` or call real providers."""

from __future__ import annotations

import pytest

from neuroroute.config import Settings

FAKE_KEY = "test-openai-key-not-real"

ENV_VARS = [
    "OPENAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "OLLAMA_URL", "TAVILY_API_KEY",
    "MODEL_TIER1", "MODEL_TIER2", "MODEL_TIER3", "MODEL_VERIFIER", "MODEL_VISION",
    "EMBEDDING_MODEL", "QDRANT_URL", "REDIS_URL", "DATABASE_URL",
    "MAX_COST_PER_QUERY_USD", "MAX_LATENCY_MS", "POLICIES_PATH",
    "RAG_ENABLED", "QDRANT_COLLECTION", "RAG_TOP_K", "WHISPER_MODEL", "MAX_UPLOAD_MB",
    "ROUTER_MODEL_PATH", "CACHE_ENABLED", "CACHE_SIMILARITY_THRESHOLD", "CACHE_TTL_S",
    "CACHE_MAX_ENTRIES", "NEUROROUTE_API_URL", "GATEWAY_API_KEY", "WEB_SEARCH_FALLBACK",
    "RATE_LIMIT_PER_MINUTE", "DAILY_BUDGET_USD", "TRUSTED_PROXY_HOPS",
]  # fmt: skip


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        openai_api_key=FAKE_KEY,
        model_tier1="openai:tier1-model",
        model_tier2="openai:tier2-model",
        model_tier3="openai:tier3-model",
    )
