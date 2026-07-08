"""Research mode: search several sources, read them, synthesize with citations."""

from __future__ import annotations

import asyncio
import re

from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage
from assistant.web.errors import WebError
from assistant.web.http import get_text
from assistant.web.search import SearchProvider, SearchResult

_SYSTEM = (
    "You are a research assistant. Using ONLY the numbered sources provided, write a "
    "concise, accurate answer to the user's question. Cite claims inline with [n] that "
    "refer to the source numbers. If the sources conflict or don't cover something, say "
    "so. Do not invent sources or facts."
)


class PageFetcher:
    """Fetches a URL and extracts its main text (trafilatura, with a fallback)."""

    async def fetch(self, url: str) -> str:
        html = await get_text(url, timeout=15.0)
        return await asyncio.to_thread(self._extract, html)

    def _extract(self, html: str) -> str:
        try:
            import trafilatura
        except ImportError:
            return _strip_html(html)
        extracted = trafilatura.extract(html, include_comments=False, include_tables=False)
        return extracted or _strip_html(html)


class ResearchEngine:
    """Multi-source research: search -> read top results -> cited synthesis."""

    def __init__(
        self,
        router: ModelRouter,
        search: SearchProvider,
        fetcher: PageFetcher | None = None,
        *,
        provider: str | None = None,
        max_sources: int = 4,
        max_chars_per_source: int = 2500,
        max_tokens: int = 900,
    ) -> None:
        self._router = router
        self._search = search
        self._fetcher = fetcher or PageFetcher()
        self._provider = provider
        self._max_sources = max_sources
        self._max_chars = max_chars_per_source
        self._max_tokens = max_tokens

    async def research(self, query: str) -> str:
        results = await self._search.search(query, max_results=self._max_sources * 2)
        top = [r for r in results if r.url][: self._max_sources]
        if not top:
            raise WebError(f"no search results for {query!r}", kind="not_found")

        documents: list[tuple[SearchResult, str]] = []
        for result in top:
            try:
                text = await self._fetcher.fetch(result.url)
            except WebError:
                text = ""
            documents.append((result, (text or result.snippet)[: self._max_chars]))

        return await self._synthesize(query, documents)

    async def _synthesize(self, query: str, documents: list[tuple[SearchResult, str]]) -> str:
        blocks = []
        for i, (result, text) in enumerate(documents, start=1):
            blocks.append(f"[{i}] {result.title} ({result.url})\n{text}")
        prompt = f"Question: {query}\n\nSources:\n\n" + "\n\n".join(blocks)
        completion = await self._router.generate(
            [ChatMessage.system(_SYSTEM), ChatMessage.user(prompt)],
            provider=self._provider,
            max_tokens=self._max_tokens,
        )
        citations = "\n".join(
            f"[{i}] {r.title} - {r.url}" for i, (r, _t) in enumerate(documents, 1)
        )
        return f"{completion.message.content.strip()}\n\nSources:\n{citations}"


def _strip_html(html: str) -> str:
    without_scripts = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", without_scripts)
    return re.sub(r"\s+", " ", text).strip()
