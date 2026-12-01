"""Groq adapter (OpenAI-style chat API, used for an ultra-cheap tier 1)."""

from __future__ import annotations

from typing import Any

import groq

from neuroroute.executor.adapters.base import (
    AdapterError,
    CompletionOptions,
    LLMAdapter,
    Message,
    RawCompletion,
    TransientAdapterError,
)


class GroqAdapter(LLMAdapter):
    provider = "groq"

    def __init__(self, model: str, *, api_key: str, client: Any | None = None, **kwargs: Any):
        super().__init__(model, **kwargs)
        self._client = client or groq.AsyncGroq(
            api_key=api_key, max_retries=0, timeout=self.timeout_s
        )

    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        request: dict[str, Any] = {"model": self.model, "messages": messages}
        if options.max_output_tokens is not None:
            request["max_tokens"] = options.max_output_tokens
        if options.temperature is not None:
            request["temperature"] = options.temperature
        if options.response_format is not None:
            request["response_format"] = options.response_format
        request.update(options.extra)
        try:
            response = await self._client.chat.completions.create(**request)
        except (groq.APITimeoutError, groq.APIConnectionError, groq.RateLimitError) as exc:
            raise TransientAdapterError(f"groq: {type(exc).__name__}", provider="groq") from exc
        except groq.APIStatusError as exc:
            if exc.status_code >= 500 or exc.status_code == 429:
                raise TransientAdapterError(
                    f"groq: HTTP {exc.status_code}", provider="groq"
                ) from exc
            raise AdapterError(
                f"groq: {type(exc).__name__} (HTTP {exc.status_code})", provider="groq"
            ) from exc

        choice = response.choices[0] if response.choices else None
        text = (choice.message.content if choice and choice.message else None) or ""
        usage = getattr(response, "usage", None)
        return RawCompletion(
            text=text,
            tokens_in=getattr(usage, "prompt_tokens", None) if usage else None,
            tokens_out=getattr(usage, "completion_tokens", None) if usage else None,
            finish_reason=getattr(choice, "finish_reason", None) if choice else None,
        )

    async def aclose(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
