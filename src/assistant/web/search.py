"""Keyless web search + news via DuckDuckGo (ddgs), behind an interface.

ddgs is synchronous and can be rate-limited, so calls run off the event loop
and failures degrade to a clean :class:`WebError`. The :class:`SearchProvider`
protocol keeps the backend swappable (e.g. a keyed API later).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str = ""


class SearchProvider(Protocol):
    async def search(self, query: str, *, max_results: int = 8) -> list[SearchResult]: ...
    async def news(self, query: str, *, max_results: int = 8) -> list[SearchResult]: ...


class DdgsSearch:
    """DuckDuckGo-backed search/news (no API key)."""

    async def search(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        return await asyncio.to_thread(self._text_sync, query, max_results)

    async def news(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        return await asyncio.to_thread(self._news_sync, query, max_results)

    def _ddgs(self) -> Any:
        from assistant.web.errors import WebError

        try:
            from ddgs import DDGS
        except ImportError as exc:
            raise WebError(
                "web search needs the 'ddgs' package (the 'web' extra)", kind="backend_missing"
            ) from exc
        return DDGS

    def _text_sync(self, query: str, max_results: int) -> list[SearchResult]:
        rows = self._run(lambda d: d.text(query, max_results=max_results))
        return [
            SearchResult(
                title=str(r.get("title", "")),
                url=str(r.get("href") or r.get("url", "")),
                snippet=str(r.get("body", "")),
            )
            for r in rows
        ]

    def _news_sync(self, query: str, max_results: int) -> list[SearchResult]:
        rows = self._run(lambda d: d.news(query, max_results=max_results))
        return [
            SearchResult(
                title=str(r.get("title", "")),
                url=str(r.get("url") or r.get("href", "")),
                snippet=str(r.get("body", "")),
                source=str(r.get("source", "") or r.get("date", "")),
            )
            for r in rows
        ]

    def _run(self, call: Any) -> list[dict[str, Any]]:
        from assistant.web.errors import WebError

        ddgs_cls = self._ddgs()
        try:
            with ddgs_cls() as ddgs:
                return list(call(ddgs))
        except Exception as exc:
            message = str(exc).lower()
            if "rate" in message or "429" in message or "202" in message:
                raise WebError(f"search was rate-limited: {exc}", kind="rate_limited") from exc
            raise WebError(f"search failed: {exc}", kind="backend_error") from exc
