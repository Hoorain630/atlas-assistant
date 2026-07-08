"""Web plugin argument handling + formatting, with capabilities mocked."""

from __future__ import annotations

from typing import Any

import pytest

import assistant.plugins.builtin.finance as finance_mod
import assistant.plugins.builtin.weather as weather_mod
import assistant.plugins.builtin.wikipedia as wiki_mod
import assistant.plugins.builtin.youtube as youtube_mod
from assistant.plugins.builtin.browser import BrowserPlugin
from assistant.plugins.builtin.finance import FinancePlugin
from assistant.plugins.builtin.weather import WeatherPlugin
from assistant.plugins.builtin.web_search import WebSearchPlugin
from assistant.plugins.builtin.wikipedia import WikipediaPlugin
from assistant.plugins.builtin.youtube import YouTubePlugin
from assistant.web.errors import WebError
from assistant.web.reference import StockQuote, Weather, WikiSummary
from assistant.web.search import SearchResult
from assistant.web.youtube import Video


class FakeSearch:
    def __init__(self, results: list[SearchResult], *, error: WebError | None = None) -> None:
        self._results = results
        self._error = error

    async def search(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        if self._error:
            raise self._error
        return self._results

    async def news(self, query: str, *, max_results: int = 8) -> list[SearchResult]:
        return self._results


async def test_web_search_formats_results() -> None:
    results = [SearchResult("Title A", "https://a", "snippet a")]
    plugin = WebSearchPlugin(FakeSearch(results), max_results=5)
    out = await plugin.execute({"query": "python"})
    assert "Title A" in out and "https://a" in out


async def test_web_search_error_becomes_error_string() -> None:
    search = FakeSearch([], error=WebError("rate", kind="rate_limited"))
    plugin = WebSearchPlugin(search, max_results=5)
    out = await plugin.execute({"query": "x"})
    assert out.startswith("ERROR:") and "rate_limited" in out


async def test_weather_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_weather(place: str) -> Weather:
        return Weather(
            place="Lahore, PK", temperature_c=30.0, wind_kph=12.0, description="clear sky"
        )

    monkeypatch.setattr(weather_mod, "weather", fake_weather)
    out = await WeatherPlugin().execute({"place": "Lahore"})
    assert "Lahore, PK" in out and "30" in out and "clear sky" in out


async def test_wikipedia_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_lookup(query: str) -> WikiSummary:
        return WikiSummary(title="Tea", extract="A beverage.", url="https://en.wikipedia.org/wiki/Tea")

    monkeypatch.setattr(wiki_mod, "wikipedia_lookup", fake_lookup)
    out = await WikipediaPlugin().execute({"query": "tea"})
    assert "Tea" in out and "beverage" in out


async def test_finance_stock(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_quote(symbol: str) -> StockQuote:
        return StockQuote(symbol="AAPL", price=204.0, change_pct=2.0, currency="USD")

    monkeypatch.setattr(finance_mod, "stock_quote", fake_quote)
    out = await FinancePlugin().execute({"action": "stock", "symbol": "AAPL"})
    assert "AAPL" in out and "204" in out


async def test_finance_crypto(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_prices(coins: list[str], *, vs: str = "usd") -> dict[str, float]:
        return {"bitcoin": 65000.0}

    monkeypatch.setattr(finance_mod, "crypto_prices", fake_prices)
    out = await FinancePlugin().execute({"action": "crypto", "coins": "bitcoin"})
    assert "bitcoin" in out and "65,000" in out


async def test_youtube_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_search(query: str, *, max_results: int = 5) -> list[Video]:
        return [Video(title="Cool video", url="https://youtu.be/x", channel="ch", duration="3:20")]

    monkeypatch.setattr(youtube_mod, "youtube_search", fake_search)
    out = await YouTubePlugin(max_results=5).execute({"query": "cats"})
    assert "Cool video" in out and "https://youtu.be/x" in out


class FakeBrowser:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def navigate(self, url: str) -> str:
        self.calls.append(("navigate", url))
        return "Example Domain"

    async def read(self, *, max_chars: int = 6000) -> str:
        self.calls.append(("read", None))
        return "page text"

    async def click(self, target: str) -> str:
        self.calls.append(("click", target))
        return f"clicked {target!r}"

    async def type_text(self, selector: str, text: str) -> str:
        self.calls.append(("type", (selector, text)))
        return "typed"

    async def aclose(self) -> None:
        self.calls.append(("close", None))


async def test_browser_plugin_dispatch() -> None:
    browser = FakeBrowser()
    plugin = BrowserPlugin(browser)  # type: ignore[arg-type]
    assert "Example Domain" in await plugin.execute({"action": "navigate", "url": "https://example.com"})
    assert await plugin.execute({"action": "read"}) == "page text"
    await plugin.execute({"action": "click", "target": "More information"})
    await plugin.execute({"action": "type", "selector": "#q", "text": "hi"})
    await plugin.aclose()
    kinds = [c[0] for c in browser.calls]
    assert kinds == ["navigate", "read", "click", "type", "close"]
