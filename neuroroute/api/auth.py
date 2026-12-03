"""Optional shared API key for the gateway.

When `GATEWAY_API_KEY` is set, every endpoint except the health check and the API docs
needs `Authorization: Bearer <key>` (what OpenAI clients send) or `X-API-Key: <key>`.
When it is unset the gateway stays open, as for local development.
"""

from __future__ import annotations

import hmac
import os
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

KEY_ENV = "GATEWAY_API_KEY"
OPEN_PATHS = frozenset({"/health", "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})


def client_headers(key: str | None = None) -> dict[str, str]:
    """Auth header for API clients (dashboard, MCP server, scripts); empty when unset."""
    value = key if key is not None else os.environ.get(KEY_ENV, "")
    return {"Authorization": f"Bearer {value.strip()}"} if value.strip() else {}


def presented_key(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return request.headers.get("x-api-key", "").strip()


def is_authorized(request: Request, expected: str | None) -> bool:
    if not expected or request.url.path in OPEN_PATHS:
        return True
    return hmac.compare_digest(presented_key(request).encode(), expected.encode())


def unauthorized(path: str) -> JSONResponse:
    message = "missing or invalid API key; send Authorization: Bearer <GATEWAY_API_KEY>"
    if path.startswith("/v1/"):
        body: dict[str, object] = {"error": {"message": message, "type": "invalid_request_error",
                                             "param": None, "code": "invalid_api_key"}}  # fmt: skip
    else:
        body = {"detail": message}
    return JSONResponse(body, status_code=401, headers={"WWW-Authenticate": "Bearer"})


Middleware = Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]


def key_middleware(expected_key: Callable[[], str | None]) -> Middleware:
    """HTTP middleware; `expected_key()` returns the configured key or None."""

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not is_authorized(request, expected_key()):
            return unauthorized(request.url.path)
        return await call_next(request)

    return middleware
