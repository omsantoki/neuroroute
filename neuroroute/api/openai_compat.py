"""OpenAI-compatible chat completions, so any OpenAI client can use NeuroRoute.

Point a client at the gateway (`base_url="http://localhost:8000/v1"`) and pick the mode
with the model name: `neuroroute-cheap`, `neuroroute-balanced`, `neuroroute-best`. Any
other name means balanced, so clients with a hard-coded model name keep working.
Sampling options (`temperature`, `max_tokens`, ...) are accepted and ignored: the router
chooses the models. Streaming sends the finished answer as server-sent events, because
the answer is only known after confidence scoring.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from neuroroute.config import get_settings
from neuroroute.types import Attachment, RouteResult, RoutingMode

MODELS: dict[str, RoutingMode] = {
    "neuroroute": "balanced",
    "neuroroute-cheap": "cheap",
    "neuroroute-balanced": "balanced",
    "neuroroute-best": "best",
}
_DATA_URL = re.compile(
    r"^data:(?P<mime>[\w.+-]+/[\w.+-]+)?(?:;[^,;]*)*?;base64,(?P<data>.*)$", re.S
)
HISTORY_HEADER = "Earlier messages, for context:"
ROLE_NAMES = {"system": "System", "developer": "System", "user": "User", "assistant": "Assistant"}

RouteFn = Callable[..., Awaitable[RouteResult]]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | list[dict[str, Any]] | None = None


class StreamOptions(BaseModel):
    model_config = ConfigDict(extra="allow")

    include_usage: bool = False


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")  # temperature, max_tokens, ... are ignored

    model: str = "neuroroute"
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    stream_options: StreamOptions | None = None
    n: int | None = None
    tools: list[Any] | None = None


class OpenAIError(Exception):
    def __init__(self, status: int, message: str, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code

    def response(self) -> JSONResponse:
        kind = "invalid_request_error" if self.status < 500 else "api_error"
        body = {"error": {"message": self.message, "type": kind, "param": None, "code": self.code}}
        return JSONResponse(body, status_code=self.status)


def resolve_model(name: str) -> tuple[str, RoutingMode]:
    """Model name to (name reported back, mode). Unknown names mean balanced."""
    key = name.strip().lower()
    if key in MODELS:
        return key, MODELS[key]
    return "neuroroute-balanced", "balanced"


def _text_and_images(message: ChatMessage, max_bytes: int) -> tuple[str, list[Attachment]]:
    content = message.content
    if content is None:
        return "", []
    if isinstance(content, str):
        return content, []
    texts: list[str] = []
    images: list[Attachment] = []
    for part in content:
        kind = part.get("type")
        if kind == "text":
            texts.append(str(part.get("text", "")))
        elif kind == "image_url":
            url = part.get("image_url")
            url = url.get("url", "") if isinstance(url, dict) else str(url or "")
            images.append(_image_attachment(url, len(images), max_bytes))
        else:
            raise OpenAIError(400, f"content part type '{kind}' is not supported")
    return "\n".join(t for t in texts if t), images


def _image_attachment(url: str, index: int, max_bytes: int) -> Attachment:
    match = _DATA_URL.match(url)
    if match is None:
        raise OpenAIError(
            400, "only data: URLs are supported for images (the gateway does not fetch URLs)"
        )
    mime = match.group("mime") or "image/png"
    try:
        data = base64.b64decode(match.group("data"), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise OpenAIError(400, "image data URL is not valid base64") from exc
    if len(data) > max_bytes:
        raise OpenAIError(413, "image exceeds the upload limit", "payload_too_large")
    extension = mime.split("/", 1)[1].split("+", 1)[0]
    return Attachment(filename=f"image_{index}.{extension}", content_type=mime, data=data)


def build_query(
    messages: list[ChatMessage], max_bytes: int = 10 * 1024 * 1024
) -> tuple[str, list[Attachment]]:
    """The routed query: the last user message, then earlier turns as context.

    The request comes first so the analyzer profiles it as it would the bare question;
    header words are chosen so they match none of its keyword lists ("current request"
    would flag a web search).
    """
    last_user = max((i for i, m in enumerate(messages) if m.role == "user"), default=None)
    if last_user is None:
        raise OpenAIError(400, "messages must contain a user message")
    request_text, attachments = _text_and_images(messages[last_user], max_bytes)
    if not request_text.strip():
        if not attachments:
            raise OpenAIError(400, "the last user message has no text")
        request_text = "Describe the attached image."
    history: list[str] = []
    for message in messages[:last_user]:
        if message.role not in ROLE_NAMES:
            continue
        text, images = _text_and_images(message, max_bytes)
        if images:
            text = (text + " [image]").strip()
        if text.strip():
            history.append(f"{ROLE_NAMES[message.role]}: {text.strip()}")
    if not history:
        return request_text, attachments
    transcript = "\n".join(history)
    return f"{request_text}\n\n{HISTORY_HEADER}\n{transcript}", attachments


def usage(result: RouteResult) -> dict[str, int]:
    prompt = sum(n.tokens_in for n in result.nodes)
    completion = sum(n.tokens_out for n in result.nodes)
    return {"prompt_tokens": prompt, "completion_tokens": completion,
            "total_tokens": prompt + completion}  # fmt: skip


def routing_info(result: RouteResult) -> dict[str, Any]:
    return {
        "query_id": result.query_id,
        "mode": result.mode,
        "cost_usd": result.total_cost_usd,
        "latency_ms": round(result.total_latency_ms, 1),
        "confidence": result.confidence,
        "escalations": result.escalations,
        "stop_reason": result.stop_reason,
        "path": result.path,
        "cache_hit": result.cache_hit,
        "cached_from": result.cached_from,
    }


def completion_body(result: RouteResult, model: str, created: int) -> dict[str, Any]:
    return {
        "id": f"chatcmpl-{result.query_id}",
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": result.answer, "refusal": None},
            "logprobs": None,
            "finish_reason": "stop",
        }],
        "usage": usage(result),
        "neuroroute": routing_info(result),
    }  # fmt: skip


def stream_events(
    result: RouteResult, model: str, created: int, include_usage: bool
) -> AsyncIterator[str]:
    base = {"id": f"chatcmpl-{result.query_id}", "object": "chat.completion.chunk",
            "created": created, "model": model}  # fmt: skip

    def chunk(delta: dict[str, Any], finish: str | None, **extra: Any) -> str:
        choices = [{"index": 0, "delta": delta, "logprobs": None, "finish_reason": finish}]
        return f"data: {json.dumps({**base, 'choices': choices, **extra})}\n\n"

    async def events() -> AsyncIterator[str]:
        yield chunk({"role": "assistant", "content": ""}, None)
        yield chunk({"content": result.answer}, None)
        yield chunk({}, "stop", neuroroute=routing_info(result))
        if include_usage:
            yield f"data: {json.dumps({**base, 'choices': [], 'usage': usage(result)})}\n\n"
        yield "data: [DONE]\n\n"

    return events()


def build_openai_router(route: RouteFn) -> APIRouter:
    """`route(request, query, mode, attachments, use_cache)` runs one routed query and
    raises HTTPException on failure (the same function behind `POST /route`)."""
    router = APIRouter(prefix="/v1", tags=["openai-compatible"])

    @router.get("/models")
    async def list_models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [
                {"id": name, "object": "model", "created": 0, "owned_by": "neuroroute"}
                for name in MODELS
            ],  # fmt: skip
        }

    @router.post("/chat/completions", response_model=None)
    async def chat_completions(
        request: Request, body: Annotated[dict[str, Any], Body()]
    ) -> JSONResponse | StreamingResponse:
        try:
            chat = _parse(body)
            if chat.n not in (None, 1):
                raise OpenAIError(400, "n must be 1")
            if chat.tools:
                raise OpenAIError(400, "tools and function calling are not supported")
            model, mode = resolve_model(chat.model)
            max_bytes = int(get_settings().max_upload_mb * 1024 * 1024)
            query, attachments = build_query(chat.messages, max_bytes)
            use_cache = "no-cache" not in request.headers.get("cache-control", "").lower()
            try:
                result = await route(request, query, mode, attachments or None, use_cache)
            except HTTPException as exc:
                detail = exc.detail
                message = detail.get("message", str(detail)) if isinstance(detail, dict) else detail
                raise OpenAIError(exc.status_code, str(message), "routing_failed") from exc
        except OpenAIError as exc:
            return exc.response()
        created = int(time.time())
        if chat.stream:
            include = bool(chat.stream_options and chat.stream_options.include_usage)
            return StreamingResponse(
                stream_events(result, model, created, include), media_type="text/event-stream"
            )
        return JSONResponse(completion_body(result, model, created))

    return router


def _parse(body: dict[str, Any]) -> ChatRequest:
    try:
        return ChatRequest.model_validate(body)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise OpenAIError(400, f"invalid request: {where}: {first.get('msg')}") from exc
