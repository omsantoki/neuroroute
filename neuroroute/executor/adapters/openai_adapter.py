"""OpenAI Chat Completions adapter."""

from __future__ import annotations

from typing import Any

import openai

from neuroroute.executor.adapters.base import (
    AdapterError,
    CompletionOptions,
    LLMAdapter,
    Message,
    RawCompletion,
    TransientAdapterError,
)

_QUOTA_ERRORS = frozenset({"insufficient_quota", "credit_balance_exhausted"})
_REASONING_PREFIXES = ("gpt-5", "o1", "o3", "o4")


def is_reasoning_model(model: str) -> bool:
    """Reasoning models reject temperature/max_tokens and take reasoning_effort."""
    return model.startswith(_REASONING_PREFIXES)


def map_openai_error(exc: Exception) -> AdapterError:
    """Classify an OpenAI SDK exception as transient (retry) or permanent."""
    # An exhausted quota also arrives as HTTP 429, but retrying cannot help.
    if getattr(exc, "type", None) in _QUOTA_ERRORS or getattr(exc, "code", None) in _QUOTA_ERRORS:
        return AdapterError("openai: insufficient_quota (add API credits)", provider="openai")
    if isinstance(
        exc,
        openai.APITimeoutError
        | openai.APIConnectionError
        | openai.RateLimitError
        | openai.InternalServerError,
    ):
        return TransientAdapterError(f"openai: {type(exc).__name__}", provider="openai")
    if isinstance(exc, openai.APIStatusError):
        if exc.status_code >= 500 or exc.status_code == 429:
            return TransientAdapterError(f"openai: HTTP {exc.status_code}", provider="openai")
        return AdapterError(
            f"openai: {type(exc).__name__} (HTTP {exc.status_code})", provider="openai"
        )
    return AdapterError(f"openai: {type(exc).__name__}", provider="openai")


class OpenAIAdapter(LLMAdapter):
    provider = "openai"

    def __init__(
        self,
        model: str,
        *,
        api_key: str,
        base_url: str | None = None,
        client: Any | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model, **kwargs)
        self._client = client or openai.AsyncOpenAI(
            api_key=api_key, base_url=base_url, max_retries=0, timeout=self.timeout_s
        )

    def build_request(self, messages: list[Message], options: CompletionOptions) -> dict[str, Any]:
        request: dict[str, Any] = {"model": self.model, "messages": messages}
        reasoning = is_reasoning_model(self.model)
        if options.max_output_tokens is not None:
            key = "max_completion_tokens" if reasoning else "max_tokens"
            request[key] = options.max_output_tokens
        if options.temperature is not None and not reasoning:
            request["temperature"] = options.temperature
        if options.reasoning_effort is not None and reasoning:
            request["reasoning_effort"] = options.reasoning_effort
        if options.response_format is not None:
            request["response_format"] = options.response_format
        request.update(options.extra)
        return request

    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        try:
            response = await self._client.chat.completions.create(
                **self.build_request(messages, options)
            )
        except openai.OpenAIError as exc:
            raise map_openai_error(exc) from exc

        choice = response.choices[0] if response.choices else None
        text = (choice.message.content if choice and choice.message else None) or ""
        usage = getattr(response, "usage", None)
        cached = 0
        if usage is not None:
            details = getattr(usage, "prompt_tokens_details", None)
            cached = int(getattr(details, "cached_tokens", 0) or 0) if details else 0
        return RawCompletion(
            text=text,
            tokens_in=getattr(usage, "prompt_tokens", None) if usage else None,
            tokens_out=getattr(usage, "completion_tokens", None) if usage else None,
            cached_tokens_in=cached,
            finish_reason=getattr(choice, "finish_reason", None) if choice else None,
        )

    async def aclose(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
