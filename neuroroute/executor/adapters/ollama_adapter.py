"""Ollama adapter for locally hosted models (`POST /api/chat`)."""

from __future__ import annotations

from typing import Any

import httpx

from neuroroute.executor.adapters.base import (
    AdapterError,
    CompletionOptions,
    LLMAdapter,
    Message,
    RawCompletion,
    TransientAdapterError,
)


class OllamaAdapter(LLMAdapter):
    provider = "ollama"

    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        client: httpx.AsyncClient | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model, **kwargs)
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=self.timeout_s)

    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        model_options: dict[str, Any] = {}
        if options.max_output_tokens is not None:
            model_options["num_predict"] = options.max_output_tokens
        if options.temperature is not None:
            model_options["temperature"] = options.temperature
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "stream": False}
        if model_options:
            payload["options"] = model_options
        if options.response_format is not None:
            payload["format"] = "json"
        payload.update(options.extra)
        try:
            response = await self._client.post(f"{self.base_url}/api/chat", json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientAdapterError(f"ollama: {type(exc).__name__}", provider="ollama") from exc
        if response.status_code >= 500 or response.status_code == 429:
            raise TransientAdapterError(f"ollama: HTTP {response.status_code}", provider="ollama")
        if response.status_code >= 400:
            raise AdapterError(f"ollama: HTTP {response.status_code}", provider="ollama")

        body = response.json()
        return RawCompletion(
            text=(body.get("message") or {}).get("content", ""),
            tokens_in=body.get("prompt_eval_count"),
            tokens_out=body.get("eval_count"),
            finish_reason=body.get("done_reason"),
        )

    async def aclose(self) -> None:
        await self._client.aclose()
