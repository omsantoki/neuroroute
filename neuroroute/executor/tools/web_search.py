"""Web lookup: the Tavily API when TAVILY_API_KEY is set, else Wikipedia's public API."""

from __future__ import annotations

from typing import Any

import httpx

TAVILY_URL = "https://api.tavily.com/search"
WIKIPEDIA_URL = "https://en.wikipedia.org/w/api.php"
# Wikipedia asks API clients to identify themselves; nothing about the caller is sent.
WIKIPEDIA_USER_AGENT = "NeuroRoute/0.1 (open-source inference gateway; httpx)"


class WebSearchError(RuntimeError):
    """The search provider failed."""


class TavilySearch:
    provider = "tavily"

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


class WikipediaSearch:
    """Key-free lookup: MediaWiki search plus the intro text of the top pages.

    Only the query text is sent. Wikipedia is an encyclopedia, not a news feed, so the
    results are labelled as such for the model.
    """

    provider = "wikipedia"

    def __init__(
        self,
        *,
        max_results: int = 3,
        timeout_s: float = 6.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.max_results = max_results
        self._client = client or httpx.AsyncClient(
            timeout=timeout_s, headers={"User-Agent": WIKIPEDIA_USER_AGENT}
        )

    async def search(self, query: str) -> list[dict[str, Any]]:
        params: dict[str, str | int] = {
            "action": "query", "format": "json", "formatversion": 2, "utf8": 1,
            "generator": "search", "gsrsearch": query[:300], "gsrlimit": self.max_results,
            "prop": "extracts|info", "exintro": 1, "explaintext": 1,
            "exlimit": self.max_results, "inprop": "url",
        }  # fmt: skip
        try:
            response = await self._client.get(WIKIPEDIA_URL, params=params)
            response.raise_for_status()
            pages = response.json().get("query", {}).get("pages", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise WebSearchError(f"wikipedia lookup failed: {type(exc).__name__}") from None
        pages = sorted(pages, key=lambda p: p.get("index", 0))
        return [
            {
                "title": p.get("title", ""),
                "url": p.get("fullurl", ""),
                "content": (p.get("extract") or "").strip(),
            }
            for p in pages
            if (p.get("extract") or "").strip()
        ]

    async def aclose(self) -> None:
        await self._client.aclose()


def format_results(results: list[dict[str, Any]], max_chars: int = 600) -> str:
    return "\n\n".join(
        f"[{i}] {r['title']} ({r['url']})\n{r['content'][:max_chars]}"
        for i, r in enumerate(results, 1)
    )
