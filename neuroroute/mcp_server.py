"""MCP server exposing NeuroRoute as a `route_query` tool over streamable HTTP.

    uv run python -m neuroroute.mcp_server --port 8765     # http://localhost:8765/mcp

The server calls the NeuroRoute API over HTTP (`NEUROROUTE_API_URL`, default
http://localhost:8000), so it needs no model keys of its own.
"""

from __future__ import annotations

import argparse
import os
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from neuroroute.api.auth import client_headers

DEFAULT_API_URL = "http://localhost:8000"
INSTRUCTIONS = (
    "NeuroRoute answers a query with the cheapest model path that is confident enough, "
    "escalating to stronger models only when needed. Use `route_query` for any question; "
    "mode 'cheap' minimises cost, 'best' maximises quality, 'balanced' is the default."
)


def api_url() -> str:
    return (os.environ.get("NEUROROUTE_API_URL") or DEFAULT_API_URL).rstrip("/")


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    """The parts of a RouteResult an MCP host needs."""
    return {
        "answer": result.get("answer", ""),
        "query_id": result.get("query_id"),
        "mode": result.get("mode"),
        "cost_usd": result.get("total_cost_usd"),
        "latency_ms": result.get("total_latency_ms"),
        "confidence": result.get("confidence"),
        "escalations": result.get("escalations"),
        "stop_reason": result.get("stop_reason"),
        "path": result.get("path", []),
        "cache_hit": result.get("cache_hit", False),
    }


def build_server(
    base_url: str | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout_s: float = 180.0,
) -> MCPServer:
    base = (base_url or api_url()).rstrip("/")
    server = MCPServer(name="neuroroute", instructions=INSTRUCTIONS)

    @server.tool(
        name="route_query",
        description=(
            "Answer a query through the NeuroRoute gateway. Returns the answer with its "
            "cost in USD, confidence (0..1), number of escalations and the node path."
        ),
    )
    async def route_query(
        query: str, mode: Literal["cheap", "balanced", "best"] = "balanced"
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                base_url=base, timeout=timeout_s, transport=transport, headers=client_headers()
            ) as client:
                response = await client.post("/route", json={"query": query, "mode": mode})
        except httpx.HTTPError as exc:
            raise ToolError(f"NeuroRoute API at {base} is unreachable ({exc})") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text[:300]
            raise ToolError(f"NeuroRoute API returned {response.status_code}: {detail}")
        return summarize(response.json())

    return server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the NeuroRoute MCP server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT") or 8765))
    args = parser.parse_args(argv)
    security = None
    if args.host not in ("127.0.0.1", "localhost"):
        # In a container the Host header is the service name, not localhost.
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    build_server().run(
        "streamable-http", host=args.host, port=args.port, transport_security=security
    )


if __name__ == "__main__":
    main()
