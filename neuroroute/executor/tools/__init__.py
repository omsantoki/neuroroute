"""Tools the router can call: calculator, sandboxed code runner and web search."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from neuroroute.executor.runner import RunContext
from neuroroute.executor.tools.calculator import calculate
from neuroroute.executor.tools.web_search import format_results
from neuroroute.types import ExecutionNode, NodeResult


class ToolHandler:
    """Node handler for `tool` nodes; `node.params["tool"]` picks the tool."""

    def __init__(self, web_search: Any | None = None) -> None:
        self.web_search = web_search

    def supports(self, name: str) -> bool:
        if name == "calculator":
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
            return NodeResult(
                node_id=node.id,
                kind=node.kind,
                output=format_results(results),
                data={"tool": tool, "results": len(results), "context_label": "Web search results"},
            )
        raise ValueError(f"unknown tool '{tool}'")
