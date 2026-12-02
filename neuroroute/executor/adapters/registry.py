"""Builds adapters from settings, skipping providers that are not configured."""

from __future__ import annotations

from typing import Any

from neuroroute.config import ModelSpec, Settings
from neuroroute.executor.adapters.base import LLMAdapter
from neuroroute.executor.adapters.embeddings import Embedder


class ProviderNotConfiguredError(RuntimeError):
    """A model was requested from a provider whose key or URL is missing."""


class AdapterRegistry:
    """Creates and caches one adapter per `provider:model-id`."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._adapters: dict[str, LLMAdapter] = {}
        self._embedder: Embedder | None = None
        self._embedder_built = False

    def available_providers(self) -> list[str]:
        enabled = self.settings.enabled_providers()
        return [name for name in ("openai", "gemini", "groq", "ollama") if enabled[name]]

    def get(self, model: str | ModelSpec) -> LLMAdapter:
        spec = model if isinstance(model, ModelSpec) else ModelSpec.parse(model)
        key = str(spec)
        if key not in self._adapters:
            self._adapters[key] = self._build(spec)
        return self._adapters[key]

    def for_setting(self, name: str) -> LLMAdapter:
        """Adapter for a model setting such as ``"model_tier1"``."""
        return self.get(self.settings.model_spec(name))

    def _build(self, spec: ModelSpec) -> LLMAdapter:
        s = self.settings
        common: dict[str, Any] = {
            "timeout_s": s.adapter_timeout_s,
            "max_attempts": s.adapter_max_attempts,
        }
        if spec.provider == "openai":
            from neuroroute.executor.adapters.openai_adapter import OpenAIAdapter

            return OpenAIAdapter(
                spec.model_id, api_key=s.openai_api_key.get_secret_value(), **common
            )
        if spec.provider == "groq":
            if s.groq_api_key is None:
                raise ProviderNotConfiguredError("groq provider is not configured (GROQ_API_KEY)")
            from neuroroute.executor.adapters.groq_adapter import GroqAdapter

            return GroqAdapter(spec.model_id, api_key=s.groq_api_key.get_secret_value(), **common)
        if spec.provider == "gemini":
            if s.gemini_api_key is None:
                raise ProviderNotConfiguredError(
                    "gemini provider is not configured (GEMINI_API_KEY)"
                )
            from neuroroute.executor.adapters.gemini_adapter import GeminiAdapter

            return GeminiAdapter(
                spec.model_id, api_key=s.gemini_api_key.get_secret_value(), **common
            )
        if spec.provider == "ollama":
            if s.ollama_url is None:
                raise ProviderNotConfiguredError("ollama provider is not configured (OLLAMA_URL)")
            from neuroroute.executor.adapters.ollama_adapter import OllamaAdapter

            return OllamaAdapter(spec.model_id, base_url=s.ollama_url, **common)
        raise ProviderNotConfiguredError(f"unsupported provider '{spec.provider}'")

    def embedder(self) -> Embedder | None:
        """Embedder for ``EMBEDDING_MODEL``, or None when it is not set or not OpenAI."""
        if not self._embedder_built:
            self._embedder_built = True
            if self.settings.embedding_model.strip():
                spec = self.settings.model_spec("embedding_model")
                if spec.provider == "openai":
                    from neuroroute.executor.adapters.embeddings import OpenAIEmbedder

                    self._embedder = OpenAIEmbedder(
                        spec.model_id,
                        api_key=self.settings.openai_api_key.get_secret_value(),
                        timeout_s=self.settings.adapter_timeout_s,
                    )
        return self._embedder

    async def aclose(self) -> None:
        for adapter in self._adapters.values():
            await adapter.aclose()
        self._adapters.clear()
        if self._embedder is not None:
            await self._embedder.aclose()
        self._embedder = None
        self._embedder_built = False
