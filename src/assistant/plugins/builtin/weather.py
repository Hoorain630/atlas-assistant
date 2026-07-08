"""Current weather plugin (keyless Open-Meteo)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.reference import weather


class WeatherPlugin(WebPlugin):
    metadata = PluginMetadata(
        name="weather",
        description="Current weather for a place. Provide 'place' (e.g. 'Lahore').",
        permissions=("network",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"place": {"type": "string"}},
        "required": ["place"],
        "additionalProperties": False,
    }

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        report = await weather(require_str(arguments, "place"))
        return (
            f"{report.place}: {report.temperature_c:g}°C, {report.description}, "
            f"wind {report.wind_kph:g} km/h"
        )


def create_plugin(services: PluginServices) -> Plugin:
    return WeatherPlugin()
