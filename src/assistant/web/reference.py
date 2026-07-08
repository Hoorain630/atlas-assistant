"""Keyless reference data: Wikipedia, weather, stocks, crypto.

All via free, no-API-key endpoints (Wikipedia REST/action API, Open-Meteo,
Stooq, CoinGecko) using the shared async HTTP helpers.
"""

from __future__ import annotations

from dataclasses import dataclass

from assistant.web.errors import WebError
from assistant.web.http import get_json


@dataclass(frozen=True)
class WikiSummary:
    title: str
    extract: str
    url: str


async def wikipedia_lookup(query: str) -> WikiSummary:
    """Search Wikipedia and summarize the best-matching article."""
    hits = await get_json(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query", "list": "search", "srsearch": query,
            "format": "json", "srlimit": 1,
        },
    )
    results = hits.get("query", {}).get("search", [])
    if not results:
        raise WebError(f"no Wikipedia article for {query!r}", kind="not_found")
    title = results[0]["title"]
    summary = await get_json(
        f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}"
    )
    return WikiSummary(
        title=summary.get("title", title),
        extract=summary.get("extract", ""),
        url=summary.get("content_urls", {}).get("desktop", {}).get("page", ""),
    )


@dataclass(frozen=True)
class Weather:
    place: str
    temperature_c: float
    wind_kph: float
    description: str


_WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "rime fog", 51: "light drizzle", 61: "light rain",
    63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
    80: "rain showers", 95: "thunderstorm", 96: "thunderstorm with hail",
}


async def weather(place: str) -> Weather:
    """Current conditions for a place name (geocode -> Open-Meteo forecast)."""
    geo = await get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": place, "count": 1},
    )
    matches = geo.get("results") or []
    if not matches:
        raise WebError(f"could not find a place named {place!r}", kind="not_found")
    match = matches[0]
    label = ", ".join(str(match[k]) for k in ("name", "country") if match.get(k))
    data = await get_json(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": match["latitude"],
            "longitude": match["longitude"],
            "current": "temperature_2m,wind_speed_10m,weather_code",
        },
    )
    current = data.get("current", {})
    return Weather(
        place=label,
        temperature_c=float(current.get("temperature_2m", 0.0)),
        wind_kph=float(current.get("wind_speed_10m", 0.0)),
        description=_WEATHER_CODES.get(int(current.get("weather_code", -1)), "unknown"),
    )


@dataclass(frozen=True)
class StockQuote:
    symbol: str
    price: float
    change_pct: float | None
    currency: str


async def stock_quote(symbol: str) -> StockQuote:
    """Latest stock quote via Yahoo Finance's chart API (keyless)."""
    ticker = symbol.strip().upper()
    data = await get_json(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
        params={"interval": "1d", "range": "1d"},
    )
    results = (data.get("chart", {}).get("result")) or []
    meta = results[0].get("meta", {}) if results else {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise WebError(f"no quote for {symbol!r}", kind="not_found")
    previous = meta.get("chartPreviousClose") or meta.get("previousClose")
    change = ((price - previous) / previous * 100) if previous else None
    return StockQuote(
        symbol=str(meta.get("symbol", ticker)),
        price=float(price),
        change_pct=change,
        currency=str(meta.get("currency", "USD")),
    )


async def crypto_prices(ids: list[str], *, vs: str = "usd") -> dict[str, float]:
    """Prices for CoinGecko coin ids (e.g. ['bitcoin','ethereum'])."""
    if not ids:
        raise WebError("no coin ids given", kind="invalid_input")
    data = await get_json(
        "https://api.coingecko.com/api/v3/simple/price",
        params={"ids": ",".join(ids), "vs_currencies": vs},
    )
    if not data:
        raise WebError(f"no prices for {ids}", kind="not_found")
    return {coin: float(prices[vs]) for coin, prices in data.items() if vs in prices}
