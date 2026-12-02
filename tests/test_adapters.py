"""Adapter contract tests. Every provider client is a fake; no network."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest

from neuroroute.config import Settings
from neuroroute.executor.adapters import (
    AdapterError,
    AdapterRegistry,
    AdapterTimeoutError,
    CompletionOptions,
    LLMAdapter,
    ProviderNotConfiguredError,
    RawCompletion,
    TransientAdapterError,
)
from neuroroute.executor.adapters.gemini_adapter import GeminiAdapter, to_gemini_contents
from neuroroute.executor.adapters.groq_adapter import GroqAdapter
from neuroroute.executor.adapters.ollama_adapter import OllamaAdapter
from neuroroute.executor.adapters.openai_adapter import OpenAIAdapter
from neuroroute.executor.adapters.tokens import count_message_tokens, count_tokens

FAST = {"base_delay_s": 0.0, "max_delay_s": 0.0}


class ScriptedAdapter(LLMAdapter):
    """Returns or raises the scripted outcomes in order."""

    provider = "fake"

    def __init__(self, outcomes: list[Any], **kwargs: Any) -> None:
        super().__init__("fake-model", **{**FAST, **kwargs})
        self.outcomes = list(outcomes)
        self.calls = 0

    async def _complete(self, messages, options) -> RawCompletion:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome == "hang":
            await asyncio.sleep(10)
        return outcome


# ---- base contract -------------------------------------------------------


async def test_success_reports_tokens_and_latency() -> None:
    adapter = ScriptedAdapter([RawCompletion(text="hello", tokens_in=7, tokens_out=2)])
    result = await adapter.complete("hi")
    assert result.text == "hello" and result.model == "fake-model"
    assert (result.tokens_in, result.tokens_out, result.attempts) == (7, 2, 1)
    assert result.latency_ms >= 0 and not result.usage_estimated


async def test_transient_then_success_retries() -> None:
    adapter = ScriptedAdapter([TransientAdapterError("429"), RawCompletion(text="ok")])
    result = await adapter.complete("hi")
    assert result.text == "ok" and result.attempts == 2 and adapter.calls == 2


async def test_retries_exhausted_raises() -> None:
    adapter = ScriptedAdapter([TransientAdapterError("503")] * 3, max_attempts=3)
    with pytest.raises(TransientAdapterError):
        await adapter.complete("hi")
    assert adapter.calls == 3


async def test_non_transient_is_not_retried() -> None:
    adapter = ScriptedAdapter([AdapterError("bad request"), RawCompletion(text="never")])
    with pytest.raises(AdapterError):
        await adapter.complete("hi")
    assert adapter.calls == 1


async def test_timeout_raises_timeout_error() -> None:
    adapter = ScriptedAdapter(["hang"], timeout_s=0.01, max_attempts=1)
    with pytest.raises(AdapterTimeoutError):
        await adapter.complete("hi")


async def test_unexpected_exception_is_normalized() -> None:
    adapter = ScriptedAdapter([KeyError("boom")])
    with pytest.raises(AdapterError):
        await adapter.complete("hi")
    assert adapter.calls == 1


async def test_missing_usage_is_estimated() -> None:
    adapter = ScriptedAdapter([RawCompletion(text="a reasonably long answer")])
    result = await adapter.complete([{"role": "user", "content": "count these words"}])
    assert result.usage_estimated and result.tokens_in > 0 and result.tokens_out > 0


def test_token_counting() -> None:
    assert count_tokens("") == 0
    assert count_tokens("hello world") >= 1
    multi = [{"role": "user", "content": [{"type": "text", "text": "describe"}]}]
    assert count_message_tokens(multi) > 0


# ---- OpenAI --------------------------------------------------------------


class FakeOpenAICompletions:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.requests: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _openai_client(outcomes: list[Any]) -> Any:
    completions = FakeOpenAICompletions(outcomes)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def _chat_response(text: str, prompt: int = 11, completion: int = 3, cached: int = 0) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")],
        usage=SimpleNamespace(
            prompt_tokens=prompt,
            completion_tokens=completion,
            prompt_tokens_details=SimpleNamespace(cached_tokens=cached),
        ),
    )


def _status_error(cls: type[openai.APIStatusError], code: int) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    return cls("err", response=httpx.Response(code, request=request), body=None)


async def test_openai_adapter_maps_usage() -> None:
    client, completions = _openai_client([_chat_response("4", cached=5)])
    adapter = OpenAIAdapter("gpt-test", api_key="x", client=client, **FAST)
    result = await adapter.complete("2+2?", CompletionOptions(max_output_tokens=50, temperature=0))
    assert (result.text, result.tokens_in, result.tokens_out, result.cached_tokens_in) == (
        "4", 11, 3, 5,
    )  # fmt: skip
    assert completions.requests[0]["max_tokens"] == 50
    assert completions.requests[0]["temperature"] == 0


def test_openai_reasoning_model_request_shape() -> None:
    client, _ = _openai_client([])
    adapter = OpenAIAdapter("gpt-5-nano", api_key="x", client=client)
    req = adapter.build_request(
        [{"role": "user", "content": "hi"}],
        CompletionOptions(max_output_tokens=64, temperature=0.7, reasoning_effort="minimal"),
    )
    assert req["max_completion_tokens"] == 64 and "max_tokens" not in req
    assert "temperature" not in req and req["reasoning_effort"] == "minimal"


async def test_openai_rate_limit_is_retried() -> None:
    client, completions = _openai_client(
        [_status_error(openai.RateLimitError, 429), _chat_response("ok")]
    )
    adapter = OpenAIAdapter("gpt-test", api_key="x", client=client, **FAST)
    result = await adapter.complete("hi")
    assert result.text == "ok" and result.attempts == 2 and len(completions.requests) == 2


async def test_openai_bad_request_is_not_retried() -> None:
    client, completions = _openai_client([_status_error(openai.BadRequestError, 400)])
    adapter = OpenAIAdapter("gpt-test", api_key="x", client=client, **FAST)
    with pytest.raises(AdapterError) as info:
        await adapter.complete("hi")
    assert not info.value.retryable and len(completions.requests) == 1


# ---- Groq ----------------------------------------------------------------


async def test_groq_adapter() -> None:
    client, completions = _openai_client([_chat_response("pong", 4, 1)])
    adapter = GroqAdapter("llama-test", api_key="x", client=client, **FAST)
    result = await adapter.complete("ping", CompletionOptions(max_output_tokens=5))
    assert result.provider == "groq" and result.text == "pong" and result.tokens_in == 4
    assert completions.requests[0]["max_tokens"] == 5


# ---- Gemini --------------------------------------------------------------


def test_gemini_message_conversion() -> None:
    system, contents = to_gemini_contents(
        [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ]
    )
    assert system == "be brief"
    assert [c["role"] for c in contents] == ["user", "model"]


async def test_gemini_adapter() -> None:
    usage = SimpleNamespace(
        prompt_token_count=9, candidates_token_count=2, thoughts_token_count=3,
        cached_content_token_count=0,
    )  # fmt: skip
    response = SimpleNamespace(text="yes", usage_metadata=usage)

    class Models:
        async def generate_content(self, **kwargs: Any) -> Any:
            self.kwargs = kwargs
            return response

    models = Models()
    client = SimpleNamespace(aio=SimpleNamespace(models=models))
    adapter = GeminiAdapter("gemini-test", api_key="x", client=client, **FAST)
    result = await adapter.complete("ok?")
    assert (result.text, result.tokens_in, result.tokens_out) == ("yes", 9, 5)
    assert models.kwargs["model"] == "gemini-test"


# ---- Ollama --------------------------------------------------------------


async def test_ollama_adapter_and_retry() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={"message": {"content": "local"}, "prompt_eval_count": 6, "eval_count": 2},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = OllamaAdapter("llama-test", base_url="http://ollama:11434/", client=client, **FAST)
    result = await adapter.complete("hi")
    assert (result.text, result.tokens_in, result.tokens_out, result.attempts) == (
        "local", 6, 2, 2,
    )  # fmt: skip
    await adapter.aclose()


# ---- Registry ------------------------------------------------------------


def test_registry_openai_always_available(settings: Settings) -> None:
    registry = AdapterRegistry(settings)
    assert registry.available_providers() == ["openai"]
    adapter = registry.for_setting("model_tier1")
    assert isinstance(adapter, OpenAIAdapter) and adapter.model == "tier1-model"
    assert registry.get("openai:tier1-model") is adapter


def test_registry_rejects_unconfigured_provider(settings: Settings) -> None:
    registry = AdapterRegistry(settings)
    for model in ("groq:llama", "gemini:flash", "ollama:llama3"):
        with pytest.raises(ProviderNotConfiguredError, match=model.split(":")[0]):
            registry.get(model)


def test_registry_builds_optional_providers_when_configured() -> None:
    s = Settings(
        _env_file=None, openai_api_key="k", groq_api_key="g", gemini_api_key="m",
        ollama_url="http://localhost:11434",
    )  # fmt: skip
    registry = AdapterRegistry(s)
    assert registry.available_providers() == ["openai", "gemini", "groq", "ollama"]
    assert isinstance(registry.get("groq:llama"), GroqAdapter)
    assert isinstance(registry.get("gemini:flash"), GeminiAdapter)
    assert isinstance(registry.get("ollama:llama3"), OllamaAdapter)


# --- embeddings -----------------------------------------------------------


class _EmbeddingsAPI:
    def __init__(self, exc: Exception | None = None) -> None:
        self.exc = exc
        self.requests: list[dict] = []

    async def create(self, **kwargs):
        from types import SimpleNamespace

        self.requests.append(kwargs)
        if self.exc:
            raise self.exc
        data = [
            SimpleNamespace(index=i, embedding=[float(i), 1.0])
            for i in reversed(range(len(kwargs["input"])))
        ]
        return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=7))


def _embedder(api: _EmbeddingsAPI):
    from types import SimpleNamespace

    from neuroroute.executor.adapters.embeddings import OpenAIEmbedder

    return OpenAIEmbedder(
        "text-embedding-3-small", api_key="k", client=SimpleNamespace(embeddings=api)
    )


async def test_openai_embedder_returns_ordered_vectors() -> None:
    api = _EmbeddingsAPI()
    result = await _embedder(api).embed(["a", "b"])
    assert result.vectors == [[0.0, 1.0], [1.0, 1.0]]
    assert result.tokens == 7
    assert api.requests[0]["model"] == "text-embedding-3-small"


async def test_openai_embedder_maps_errors() -> None:
    import httpx
    import openai

    from neuroroute.executor.adapters.base import TransientAdapterError

    request = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    exc = openai.RateLimitError(
        "slow down", response=httpx.Response(429, request=request), body=None
    )
    with pytest.raises(TransientAdapterError):
        await _embedder(_EmbeddingsAPI(exc)).embed(["a"])


async def test_embedder_empty_input() -> None:
    api = _EmbeddingsAPI()
    assert (await _embedder(api).embed([])).vectors == []
    assert api.requests == []


def test_registry_embedder_none_without_model(settings) -> None:
    from neuroroute.executor.adapters.registry import AdapterRegistry

    assert AdapterRegistry(settings).embedder() is None


def test_registry_embedder_built_when_configured(settings) -> None:
    from neuroroute.executor.adapters.embeddings import OpenAIEmbedder
    from neuroroute.executor.adapters.registry import AdapterRegistry

    configured = settings.model_copy(update={"embedding_model": "openai:text-embedding-3-small"})
    embedder = AdapterRegistry(configured).embedder()
    assert isinstance(embedder, OpenAIEmbedder)
    assert embedder.model == "text-embedding-3-small"


@pytest.mark.parametrize(
    "error",
    [
        {"code": "insufficient_quota", "type": "insufficient_quota"},
        {"code": "credit_balance_exhausted", "type": "insufficient_quota"},
    ],
)
def test_insufficient_quota_is_not_retried(error: dict) -> None:
    from neuroroute.executor.adapters.base import TransientAdapterError
    from neuroroute.executor.adapters.openai_adapter import map_openai_error

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"error": {**error, "message": "no credits"}}
    exc = openai.RateLimitError(
        "no credits", response=httpx.Response(429, request=request, json=body), body=body["error"]
    )
    mapped = map_openai_error(exc)
    assert not isinstance(mapped, TransientAdapterError)
    assert "insufficient_quota" in str(mapped)


def test_plain_rate_limit_is_still_retried() -> None:
    from neuroroute.executor.adapters.base import TransientAdapterError
    from neuroroute.executor.adapters.openai_adapter import map_openai_error

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"error": {"code": "rate_limit_exceeded", "type": "requests", "message": "slow"}}
    exc = openai.RateLimitError(
        "slow", response=httpx.Response(429, request=request, json=body), body=body["error"]
    )
    assert isinstance(map_openai_error(exc), TransientAdapterError)
