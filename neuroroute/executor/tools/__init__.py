"""Tools the router can call: calculator, sandboxed code runner, web search and PDF text."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from neuroroute.executor.runner import RunContext
from neuroroute.executor.tools.calculator import calculate
from neuroroute.executor.tools.pdf_text import extract_pdf_text
from neuroroute.executor.tools.web_search import format_results
from neuroroute.types import Attachment, ExecutionNode, NodeResult


class ToolHandler:
    """Node handler for `tool` nodes; `node.params["tool"]` picks the tool."""

    def __init__(self, web_search: Any | None = None) -> None:
        self.web_search = web_search

    def supports(self, name: str) -> bool:
        if name in ("calculator", "pdf_text"):
            return True
        if name == "web_search":
            return self.web_search is not None
        return False

    async def __call__(
        self, node: ExecutionNode, ctx: RunContext, deps: Mapping[str, NodeResult]
    ) -> NodeResult:
        tool = node.params.get("tool")
        if tool == "calculator":
            result = calculate(ctx.query)
            return NodeResult(
                node_id=node.id,
                kind=node.kind,
                output=f"Calculator: {result.as_text()}" if result else "",
                data={
                    "tool": tool,
                    "expression": result.expression if result else None,
                    "value": result.value if result else None,
                    "numeric": result.numeric if result else None,
                    "context_label": "Exact calculation",
                },
            )
        if tool == "web_search":
            if self.web_search is None:
                raise RuntimeError("web search is not configured")
            results = await self.web_search.search(ctx.query)
            provider = getattr(self.web_search, "provider", "web")
            label = "Wikipedia lookup" if provider == "wikipedia" else "Web search results"
            return NodeResult(
                node_id=node.id,
                kind=node.kind,
                output=format_results(results),
                data={"tool": tool, "provider": provider, "results": len(results),
                      "context_label": label},
            )  # fmt: skip
        if tool == "pdf_text":
            attachment: Attachment = ctx.metadata["attachments"][node.params["index"]]
            text, pages = await asyncio.to_thread(extract_pdf_text, attachment.data)
            return NodeResult(
                node_id=node.id,
                kind=node.kind,
                output=text,
                data={"tool": tool, "pages": pages, "label": "PDF text",
                      "filename": attachment.filename},
            )  # fmt: skip
        raise ValueError(f"unknown tool '{tool}'")
