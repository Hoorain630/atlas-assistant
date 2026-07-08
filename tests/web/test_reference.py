"""Reference data parsing (Wikipedia, weather, stocks, crypto) with mocked HTTP."""

from __future__ import annotations

from typing import Any

import pytest

import assistant.web.reference as ref
from assistant.web.errors import WebError


async def test_weather_geocodes_then_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_json(url: str, *, params: Any = None) -> Any:
        if "geocoding" in url:
            return {
                "results": [
                    {"name": "Lahore", "country": "Pakistan", "latitude": 31.5, "longitude": 74.3}
                ]
            }
        return {"current": {"temperature_2m": 30.0, "wind_speed_10m": 12.0, "weather_code": 2}}

    monkeypatch.setattr(ref, "get_json", fake_get_json)
    report = await ref.weather("Lahore")
    assert report.place == "Lahore, Pakistan"
    assert report.temperature_c == 30.0
    assert report.description == "partly cloudy"


async def test_weather_unknown_place(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_json(url: str, *, params: Any = None) -> Any:
        return {"results": []}

    monkeypatch.setattr(ref, "get_json", fake_get_json)
    with pytest.raises(WebError) as exc:
        await ref.weather("Nowhereville")
    assert exc.value.kind == "not_found"


async def test_wikipedia_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_json(url: str, *, params: Any = None) -> Any:
        if "list=search" in url or (params and params.get("list") == "search"):
            return {"query": {"search": [{"title": "Tea"}]}}
        return {
            "title": "Tea",
            "extract": "Tea is a beverage.",
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Tea"}},
        }

    monkeypatch.setattr(ref, "get_json", fake_get_json)
    summary = await ref.wikipedia_lookup("tea")
    assert summary.title == "Tea"
    assert "beverage" in summary.extract
    assert summary.url.endswith("/Tea")


async def test_stock_quote(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_json(url: str, *, params: Any = None) -> Any:
        return {
            "chart": {
                "result": [
                    {"meta": {
                        "symbol": "AAPL", "regularMarketPrice": 204.0,
                        "chartPreviousClose": 200.0, "currency": "USD",
                    }}
                ]
            }
        }

    monkeypatch.setattr(ref, "get_json", fake_get_json)
    quote = await ref.stock_quote("aapl")
    assert quote.symbol == "AAPL"
    assert quote.price == 204.0
    assert quote.change_pct is not None and quote.change_pct > 0
    assert quote.currency == "USD"


async def test_crypto_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_json(url: str, *, params: Any = None) -> Any:
        return {"bitcoin": {"usd": 65000.0}, "ethereum": {"usd": 3200.0}}

    monkeypatch.setattr(ref, "get_json", fake_get_json)
    prices = await ref.crypto_prices(["bitcoin", "ethereum"])
    assert prices == {"bitcoin": 65000.0, "ethereum": 3200.0}


async def test_crypto_requires_ids() -> None:
    with pytest.raises(WebError) as exc:
        await ref.crypto_prices([])
    assert exc.value.kind == "invalid_input"
