"""Web search through the Tavily API (used only when TAVILY_API_KEY is set)."""

from __future__ import annotations

from typing import Any

import httpx

TAVILY_URL = "https://api.tavily.com/search"


class WebSearchError(RuntimeError):
    """The search provider failed."""


class TavilySearch:
    def __init__(
        self,
        api_key: str,
        *,
        max_results: int = 5,
        timeout_s: float = 8.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self.max_results = max_results
        self._client = client or httpx.AsyncClient(timeout=timeout_s)

    async def search(self, query: str) -> list[dict[str, Any]]:
        payload = {"api_key": self._api_key, "query": query, "max_results": self.max_results}
        try:
            response = await self._client.post(TAVILY_URL, json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            # Never include the request (it carries the key) in the error.
            raise WebSearchError(f"web search failed: {type(exc).__name__}") from None
        results = response.json().get("results", [])
        return [
            {"title": r.get("title", ""), "url": r.get("url", ""), "content": r.get("content", "")}
            for r in results
        ]

    async def aclose(self) -> None:
        await self._client.aclose()


def format_results(results: list[dict[str, Any]], max_chars: int = 600) -> str:
    return "\n\n".join(
        f"[{i}] {r['title']} ({r['url']})\n{r['content'][:max_chars]}"
        for i, r in enumerate(results, 1)
    )
