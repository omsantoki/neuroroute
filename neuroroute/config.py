"""Runtime configuration loaded from environment variables and `.env`.

Only ``OPENAI_API_KEY`` is required. Every other provider is optional and is
skipped when its key or URL is empty. Model settings use ``provider:model-id``.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["openai", "gemini", "groq", "ollama"]
KNOWN_PROVIDERS: tuple[str, ...] = ("openai", "gemini", "groq", "ollama")
DEFAULT_PROVIDER: Provider = "openai"

MODEL_SETTING_NAMES: tuple[str, ...] = (
    "model_tier1",
    "model_tier2",
    "model_tier3",
    "model_verifier",
    "model_vision",
    "embedding_model",
)


class ModelSpec(BaseModel):
    """A resolved model reference: which provider to call and with which model id."""

    provider: Provider
    model_id: str

    @classmethod
    def parse(cls, value: str) -> ModelSpec:
        """Parse ``provider:model-id``; a value with no prefix means ``openai``."""
        raw = value.strip()
        if not raw:
            raise ValueError("model setting is empty")
        provider, sep, model_id = raw.partition(":")
        if not sep:
            return cls(provider=DEFAULT_PROVIDER, model_id=raw)
        provider = provider.strip().lower()
        model_id = model_id.strip()
        if provider not in KNOWN_PROVIDERS:
            expected = ", ".join(KNOWN_PROVIDERS)
            raise ValueError(f"unknown model provider '{provider}' (expected one of {expected})")
        if not model_id:
            raise ValueError(f"missing model id after '{provider}:'")
        return cls(provider=provider, model_id=model_id)  # type: ignore[arg-type]

    def __str__(self) -> str:
        return f"{self.provider}:{self.model_id}"


class Settings(BaseSettings):
    """All NeuroRoute settings. Secrets are SecretStr so they never print."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        env_ignore_empty=True,
    )

    # Required provider
    openai_api_key: SecretStr

    # Optional providers
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    ollama_url: str | None = None
    tavily_api_key: SecretStr | None = None
    # Without a Tavily key, the web search tool uses Wikipedia's public API (no key).
    web_search_fallback: bool = True

    # Shared key callers must send (Authorization: Bearer ...); unset = open gateway
    gateway_api_key: SecretStr | None = None

    # Models (provider:model-id). No defaults: ids come from the environment only.
    model_tier1: str = ""
    model_tier2: str = ""
    model_tier3: str = ""
    model_verifier: str = ""
    model_vision: str = ""
    embedding_model: str = ""

    # Infrastructure
    qdrant_url: str = "http://localhost:6333"
    redis_url: str = "redis://localhost:6379/0"
    database_url: str = "postgresql+asyncpg://neuroroute:neuroroute@localhost:5432/neuroroute"

    # Budgets
    max_cost_per_query_usd: float = Field(default=0.05, gt=0)
    max_latency_ms: int = Field(default=30000, gt=0)

    # Retrieval (RAG)
    rag_enabled: bool = True
    qdrant_collection: str = "neuroroute_docs"
    rag_top_k: int = Field(default=4, ge=1, le=20)

    # Multimodal input
    whisper_model: str = "base"
    max_upload_mb: float = Field(default=10.0, gt=0)

    # Learned tier router (trained with `python -m neuroroute.analyzer.learned train`)
    router_model_path: str = "models/router.pkl"

    # Semantic response cache (Redis + embeddings), used by the API only
    cache_enabled: bool = True
    cache_similarity_threshold: float = Field(default=0.95, gt=0, le=1)
    cache_ttl_s: int = Field(default=7 * 24 * 3600, gt=0)
    cache_max_entries: int = Field(default=2000, ge=1)

    # Public deployment limits on routing endpoints (0 = off)
    rate_limit_per_minute: int = Field(default=0, ge=0)
    daily_budget_usd: float = Field(default=0.0, ge=0)
    # Proxies in front of the API whose X-Forwarded-For entries are trusted
    trusted_proxy_hops: int = Field(default=0, ge=0)

    # Routing policy file; empty means the bundled planner/policies.yaml
    policies_path: str | None = None

    # Adapter behaviour
    adapter_timeout_s: float = Field(default=60.0, gt=0)
    adapter_max_attempts: int = Field(default=3, ge=1)

    @field_validator("openai_api_key")
    @classmethod
    def _openai_key_not_empty(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("OPENAI_API_KEY must be set")
        return value

    @field_validator(
        "groq_api_key", "gemini_api_key", "tavily_api_key", "gateway_api_key", mode="before"
    )
    @classmethod
    def _blank_secret_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("ollama_url", "policies_path", mode="before")
    @classmethod
    def _blank_url_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def model_spec(self, name: str) -> ModelSpec:
        """Resolve a model setting (e.g. ``"model_tier1"``) to a ModelSpec."""
        key = name.lower()
        if key not in MODEL_SETTING_NAMES:
            raise KeyError(f"unknown model setting '{name}'")
        value = getattr(self, key)
        if not value.strip():
            raise ValueError(f"{key.upper()} is not set; add it to .env as provider:model-id")
        return ModelSpec.parse(value)

    def tier_models(self) -> dict[str, str]:
        """Model ids per routing role, safe to expose (no secrets)."""
        return {
            "tier1": self.model_tier1,
            "tier2": self.model_tier2,
            "tier3": self.model_tier3,
            "verifier": self.model_verifier,
            "vision": self.model_vision,
            "embedding": self.embedding_model,
        }

    def enabled_providers(self) -> dict[str, bool]:
        """Which providers have credentials or a URL configured."""
        return {
            "openai": True,
            "groq": self.groq_api_key is not None,
            "gemini": self.gemini_api_key is not None,
            "ollama": self.ollama_url is not None,
            "tavily": self.tavily_api_key is not None,
            "wikipedia": self.tavily_api_key is None and self.web_search_fallback,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings instance."""
    return Settings()  # type: ignore[call-arg]
