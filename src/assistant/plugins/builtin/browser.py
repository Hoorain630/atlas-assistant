"""Playwright browser-automation plugin for multi-step web tasks."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.browser import BrowserService


class BrowserPlugin(WebPlugin):
    metadata = PluginMetadata(
        name="browser",
        description=(
            "Automate a headless browser for multi-step web tasks (runs in a fresh, "
            "logged-out session). Actions: 'navigate' (url) opens a page and returns its "
            "title; 'read' returns the page's visible text; 'click' (target: CSS selector "
            "or link text); 'type' (selector, text). Call navigate first, then chain."
        ),
        permissions=("network",),
        risk="safe",
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["navigate", "read", "click", "type"]},
            "url": {"type": "string"},
            "target": {"type": "string", "description": "CSS selector or visible text ('click')."},
            "selector": {"type": "string", "description": "CSS selector ('type')."},
            "text": {"type": "string", "description": "Text to type ('type')."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, service: BrowserService) -> None:
        self._service = service

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "navigate":
            title = await self._service.navigate(require_str(arguments, "url"))
            return f"Opened: {title}"
        if action == "read":
            return await self._service.read()
        if action == "click":
            return await self._service.click(require_str(arguments, "target"))
        if action == "type":
            return await self._service.type_text(
                require_str(arguments, "selector"), str(arguments.get("text", ""))
            )
        return "ERROR: action must be navigate, read, click, or type"

    async def aclose(self) -> None:
        await self._service.aclose()


def create_plugin(services: PluginServices) -> Plugin:
    return BrowserPlugin(BrowserService(headless=services.settings.web.browser_headless))
