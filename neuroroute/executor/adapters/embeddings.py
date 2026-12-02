"""Async embedding adapters (used by confidence scoring, later by RAG and the cache)."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from neuroroute.executor.adapters.base import AdapterError, AdapterTimeoutError
from neuroroute.executor.adapters.tokens import count_tokens


class EmbeddingResult(BaseModel):
    """One vector per input text, plus usage."""

    vectors: list[list[float]]
    model: str
    provider: str
    tokens: int = Field(ge=0)
    latency_ms: float = Field(ge=0)


class Embedder(ABC):
    """Uniform async interface over an embedding model."""

    provider: str = "base"

    def __init__(self, model: str, *, timeout_s: float = 30.0) -> None:
        self.model = model
        self.timeout_s = timeout_s

    @property
    def model_ref(self) -> str:
        return f"{self.provider}:{self.model}"

    @abstractmethod
    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        """Return vectors and the provider-reported token count (None if unknown)."""

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Embed texts with a timeout. Raises AdapterError on failure."""
        if not texts:
            return EmbeddingResult(
                vectors=[], model=self.model, provider=self.provider, tokens=0, latency_ms=0.0
            )
        start = time.perf_counter()
        try:
            vectors, tokens = await asyncio.wait_for(self._embed(texts), self.timeout_s)
        except TimeoutError as exc:
            raise AdapterTimeoutError(
                f"{self.model_ref} embedding timed out after {self.timeout_s}s",
                provider=self.provider,
            ) from exc
        if len(vectors) != len(texts):
            raise AdapterError(
                f"{self.model_ref} returned {len(vectors)} vectors for {len(texts)} texts",
                provider=self.provider,
            )
        if tokens is None:
            tokens = sum(count_tokens(t) for t in texts)
        return EmbeddingResult(
            vectors=vectors,
            model=self.model,
            provider=self.provider,
            tokens=tokens,
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    async def aclose(self) -> None:  # noqa: B027 - optional hook
        """Release network resources held by the embedder."""


class OpenAIEmbedder(Embedder):
    provider = "openai"

    def __init__(
        self,
        model: str,
        *,
        api_key: str,
        client: Any | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        super().__init__(model, timeout_s=timeout_s)
        if client is None:
            import openai

            client = openai.AsyncOpenAI(api_key=api_key, max_retries=1, timeout=timeout_s)
        self._client = client

    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        import openai

        from neuroroute.executor.adapters.openai_adapter import map_openai_error

        try:
            response = await self._client.embeddings.create(model=self.model, input=texts)
        except openai.OpenAIError as exc:
            raise map_openai_error(exc) from exc
        items = sorted(response.data, key=lambda item: item.index)
        usage = getattr(response, "usage", None)
        tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
        return [list(item.embedding) for item in items], tokens

    async def aclose(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
