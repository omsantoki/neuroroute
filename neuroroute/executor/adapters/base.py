"""Base async adapter: timeout, retry with exponential backoff, token accounting."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from neuroroute.executor.adapters.tokens import count_message_tokens, count_tokens

logger = logging.getLogger(__name__)

Message = dict[str, Any]


class AdapterError(Exception):
    """A provider call failed and should not be retried."""

    def __init__(self, message: str, *, provider: str = "", retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class TransientAdapterError(AdapterError):
    """A provider call failed in a way that is worth retrying (timeout, 429, 5xx)."""

    def __init__(self, message: str, *, provider: str = "") -> None:
        super().__init__(message, provider=provider, retryable=True)


class AdapterTimeoutError(TransientAdapterError):
    """The provider did not answer within the timeout."""


class CompletionOptions(BaseModel):
    """Generation options. Adapters ignore options their provider does not support."""

    max_output_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)
    reasoning_effort: str | None = None
    response_format: dict[str, Any] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class CompletionResult(BaseModel):
    """Normalized completion output."""

    text: str
    provider: str
    model: str
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    cached_tokens_in: int = Field(default=0, ge=0)
    latency_ms: float = Field(ge=0)
    attempts: int = Field(default=1, ge=1)
    usage_estimated: bool = False
    finish_reason: str | None = None


class RawCompletion(BaseModel):
    """What a provider-specific `_complete` returns before normalization."""

    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    cached_tokens_in: int = 0
    finish_reason: str | None = None


class LLMAdapter(ABC):
    """Uniform async interface over a chat model provider."""

    provider: str = "base"

    def __init__(
        self,
        model: str,
        *,
        timeout_s: float = 60.0,
        max_attempts: int = 3,
        base_delay_s: float = 0.5,
        max_delay_s: float = 8.0,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.model = model
        self.timeout_s = timeout_s
        self.max_attempts = max_attempts
        self.base_delay_s = base_delay_s
        self.max_delay_s = max_delay_s

    @property
    def model_ref(self) -> str:
        return f"{self.provider}:{self.model}"

    @abstractmethod
    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        """Make one provider call. Raise TransientAdapterError or AdapterError on failure."""

    def _backoff(self, attempt: int) -> float:
        delay = min(self.max_delay_s, self.base_delay_s * (2**attempt))
        return delay * (0.5 + random.random() / 2)

    async def complete(
        self,
        messages: list[Message] | str,
        options: CompletionOptions | None = None,
    ) -> CompletionResult:
        """Complete a prompt with timeout and retry; always returns token counts."""
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        options = options or CompletionOptions()
        start = time.perf_counter()
        last_error: AdapterError | None = None

        for attempt in range(self.max_attempts):
            try:
                raw = await asyncio.wait_for(self._complete(messages, options), self.timeout_s)
            except TimeoutError:
                last_error = AdapterTimeoutError(
                    f"{self.model_ref} timed out after {self.timeout_s}s", provider=self.provider
                )
            except TransientAdapterError as exc:
                last_error = exc
            except AdapterError:
                raise
            except Exception as exc:  # unexpected: do not retry, but normalize
                raise AdapterError(
                    f"{self.model_ref} failed: {type(exc).__name__}", provider=self.provider
                ) from exc
            else:
                return self._normalize(raw, messages, start, attempt + 1)

            if attempt + 1 < self.max_attempts:
                delay = self._backoff(attempt)
                logger.warning(
                    "%s attempt %d failed (%s); retrying in %.2fs",
                    self.model_ref,
                    attempt + 1,
                    last_error,
                    delay,
                )
                await asyncio.sleep(delay)

        assert last_error is not None
        raise last_error

    def _normalize(
        self, raw: RawCompletion, messages: list[Message], start: float, attempts: int
    ) -> CompletionResult:
        estimated = raw.tokens_in is None or raw.tokens_out is None
        tokens_in = raw.tokens_in if raw.tokens_in is not None else count_message_tokens(messages)
        tokens_out = raw.tokens_out if raw.tokens_out is not None else count_tokens(raw.text)
        return CompletionResult(
            text=raw.text,
            provider=self.provider,
            model=self.model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cached_tokens_in=raw.cached_tokens_in,
            latency_ms=(time.perf_counter() - start) * 1000,
            attempts=attempts,
            usage_estimated=estimated,
            finish_reason=raw.finish_reason,
        )

    async def aclose(self) -> None:  # noqa: B027 - optional hook
        """Release network resources held by the adapter."""
