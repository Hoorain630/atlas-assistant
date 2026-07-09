"""DdgsSearch parsing + rate-limit mapping (ddgs backend faked)."""

from __future__ import annotations

import pytest

from assistant.web.errors import WebError
from assistant.web.search import DdgsSearch


class _FakeDDGS:
    text_rows: list = []
    news_rows: list = []
    error: Exception | None = None

    def __enter__(self) -> _FakeDDGS:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False

    def text(self, query: str, max_results: int = 8) -> list:
        if self.error:
            raise self.error
        return self.text_rows

    def news(self, query: str, max_results: int = 8) -> list:
        if self.error:
            raise self.error
        return self.news_rows


def _search_with(monkeypatch: pytest.MonkeyPatch, **attrs: object) -> DdgsSearch:
    search = DdgsSearch()
    fake = type("F", (_FakeDDGS,), attrs)
    monkeypatch.setattr(search, "_ddgs", lambda: fake)
    return search


async def test_text_search_parses_href(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"title": "Result", "href": "https://a.example", "body": "snippet"}]
    search = _search_with(monkeypatch, text_rows=rows)
    results = await search.search("python", max_results=3)
    assert results[0].title == "Result"
    assert results[0].url == "https://a.example"
    assert results[0].snippet == "snippet"


async def test_news_parses_url_key(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"title": "News", "url": "https://n.example", "body": "b", "source": "Wire"}]
    search = _search_with(monkeypatch, news_rows=rows)
    results = await search.news("python")
    assert results[0].url == "https://n.example"
    assert results[0].source == "Wire"


async def test_rate_limit_maps_to_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    search = _search_with(monkeypatch, error=RuntimeError("202 Ratelimit"))
    with pytest.raises(WebError) as exc:
        await search.search("q")
    assert exc.value.kind == "rate_limited"


async def test_other_error_maps_to_backend_error(monkeypatch: pytest.MonkeyPatch) -> None:
    search = _search_with(monkeypatch, error=RuntimeError("boom"))
    with pytest.raises(WebError) as exc:
        await search.search("q")
    assert exc.value.kind == "backend_error"
