"""Stock and cryptocurrency prices (keyless Stooq + CoinGecko)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.reference import crypto_prices, stock_quote


class FinancePlugin(WebPlugin):
    metadata = PluginMetadata(
        name="finance",
        description=(
            "Market prices. action='stock' with 'symbol' (e.g. AAPL) for a stock quote; "
            "action='crypto' with 'coins' (comma-separated CoinGecko ids like "
            "'bitcoin,ethereum') for crypto prices in USD."
        ),
        permissions=("network",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["stock", "crypto"]},
            "symbol": {"type": "string"},
            "coins": {"type": "string"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "stock":
            quote = await stock_quote(require_str(arguments, "symbol"))
            change = f" ({quote.change_pct:+.2f}% today)" if quote.change_pct is not None else ""
            return f"{quote.symbol}: {quote.price:g} {quote.currency}{change}"
        if action == "crypto":
            raw = require_str(arguments, "coins")
            coins = [c.strip().lower() for c in raw.split(",") if c.strip()]
            prices = await crypto_prices(coins)
            return "\n".join(f"{coin}: ${price:,.2f}" for coin, price in prices.items())
        return "ERROR: action must be 'stock' or 'crypto'"


def create_plugin(services: PluginServices) -> Plugin:
    return FinancePlugin()
