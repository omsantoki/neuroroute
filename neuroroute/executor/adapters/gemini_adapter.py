"""Google Gemini adapter (google-genai SDK)."""

from __future__ import annotations

from typing import Any

from neuroroute.executor.adapters.base import (
    AdapterError,
    CompletionOptions,
    LLMAdapter,
    Message,
    RawCompletion,
    TransientAdapterError,
)


def to_gemini_contents(messages: list[Message]) -> tuple[str | None, list[dict[str, Any]]]:
    """Split chat messages into a system instruction and Gemini `contents`."""
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role", "user")
        text = message.get("content", "")
        if isinstance(text, list):
            text = " ".join(p.get("text", "") for p in text if isinstance(p, dict))
        if role == "system":
            system_parts.append(str(text))
            continue
        contents.append(
            {"role": "model" if role == "assistant" else "user", "parts": [{"text": str(text)}]}
        )
    return ("\n\n".join(system_parts) or None), contents


class GeminiAdapter(LLMAdapter):
    provider = "gemini"

    def __init__(self, model: str, *, api_key: str, client: Any | None = None, **kwargs: Any):
        super().__init__(model, **kwargs)
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client = client

    async def _complete(self, messages: list[Message], options: CompletionOptions) -> RawCompletion:
        from google.genai import errors

        system, contents = to_gemini_contents(messages)
        config: dict[str, Any] = {}
        if system:
            config["system_instruction"] = system
        if options.max_output_tokens is not None:
            config["max_output_tokens"] = options.max_output_tokens
        if options.temperature is not None:
            config["temperature"] = options.temperature
        config.update(options.extra)
        try:
            response = await self._client.aio.models.generate_content(
                model=self.model, contents=contents, config=config or None
            )
        except errors.ServerError as exc:
            raise TransientAdapterError(f"gemini: HTTP {exc.code}", provider="gemini") from exc
        except errors.ClientError as exc:
            if exc.code == 429:
                raise TransientAdapterError("gemini: HTTP 429", provider="gemini") from exc
            raise AdapterError(f"gemini: HTTP {exc.code}", provider="gemini") from exc
        except (ConnectionError, OSError) as exc:
            raise TransientAdapterError(f"gemini: {type(exc).__name__}", provider="gemini") from exc

        usage = getattr(response, "usage_metadata", None)
        return RawCompletion(
            text=getattr(response, "text", None) or "",
            tokens_in=getattr(usage, "prompt_token_count", None) if usage else None,
            tokens_out=_gemini_output_tokens(usage),
            cached_tokens_in=int(getattr(usage, "cached_content_token_count", 0) or 0)
            if usage
            else 0,
        )


def _gemini_output_tokens(usage: Any) -> int | None:
    if usage is None:
        return None
    candidates = getattr(usage, "candidates_token_count", None)
    if candidates is None:
        return None
    thoughts = getattr(usage, "thoughts_token_count", None) or 0
    return int(candidates) + int(thoughts)
