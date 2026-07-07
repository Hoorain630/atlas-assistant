"""The plugin registry: registration, tool-spec export, and safe dispatch.

LLM tool calls are routed here. Dispatch is a direct call (tool calls need
answers; the bus contract forbids request/response emulation), and every
execution publishes ``PluginExecution*`` events on the bus - the same
observable fact stream the audit trail consumes.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Mapping
from time import perf_counter
from typing import Any

from loguru import logger

from assistant.core.bus import EventBus
from assistant.core.errors import EventBusError
from assistant.llm.types import ChatMessage, ToolCall, ToolSpec
from assistant.plugins.api import Plugin
from assistant.plugins.events import (
    PluginExecutionCompleted,
    PluginExecutionFailed,
    PluginExecutionStarted,
)

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_PREVIEW_CHARS = 160


class PluginRegistry:
    """Holds registered plugins and executes tool calls against them."""

    def __init__(self, *, bus: EventBus, timeout_seconds: float = 30.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._bus = bus
        self._timeout = timeout_seconds
        self._plugins: dict[str, Plugin] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._plugins)

    def get(self, name: str) -> Plugin | None:
        return self._plugins.get(name)

    def register(self, plugin: Plugin) -> None:
        """Add a plugin, validating its metadata and schema.

        Raises:
            ValueError: Invalid name, duplicate name, or non-object schema.
        """
        metadata = plugin.metadata
        if not _NAME_PATTERN.match(metadata.name):
            raise ValueError(
                f"plugin name {metadata.name!r} must be snake_case ([a-z][a-z0-9_]*)"
            )
        if metadata.name in self._plugins:
            raise ValueError(f"a plugin named {metadata.name!r} is already registered")
        if not isinstance(plugin.parameters, Mapping) or plugin.parameters.get("type") != "object":
            raise ValueError(
                f"plugin {metadata.name!r} parameters must be a JSON Schema object"
            )
        self._plugins[metadata.name] = plugin
        logger.debug(
            "Registered plugin '{}' v{} (risk={}, permissions={})",
            metadata.name,
            metadata.version,
            metadata.risk,
            list(metadata.permissions) or "none",
        )

    def tool_specs(self) -> tuple[ToolSpec, ...]:
        """The registered plugins as LLM tool definitions."""
        return tuple(
            ToolSpec(
                name=plugin.metadata.name,
                description=plugin.metadata.description,
                parameters=plugin.parameters,
            )
            for plugin in self._plugins.values()
        )

    async def execute(self, call: ToolCall) -> ChatMessage:
        """Run one tool call; always returns a tool-result message.

        Plugin exceptions and timeouts become ``"ERROR: ..."`` results the
        model can react to - a broken plugin can never crash a conversation.
        """
        plugin = self._plugins.get(call.name)
        risk = plugin.metadata.risk if plugin is not None else "safe"
        await self._publish(
            PluginExecutionStarted(
                plugin=call.name,
                call_id=call.id,
                risk=risk,
                arguments_preview=_preview(json.dumps(dict(call.arguments))),
            )
        )

        if plugin is None:
            known = ", ".join(sorted(self._plugins)) or "(none)"
            text = f"ERROR: unknown tool '{call.name}'; available tools: {known}"
            await self._report_failure(call, text, timed_out=False)
            return ChatMessage.tool_result(call.id, text)

        started = perf_counter()
        try:
            text = await asyncio.wait_for(plugin.execute(call.arguments), self._timeout)
        except TimeoutError:
            text = f"ERROR: tool '{call.name}' timed out after {self._timeout:g}s"
            await self._report_failure(call, text, timed_out=True)
            return ChatMessage.tool_result(call.id, text)
        except Exception as exc:
            logger.opt(exception=True).error("Plugin '{}' raised on execute", call.name)
            text = f"ERROR: tool '{call.name}' failed: {exc}"
            await self._report_failure(call, text, timed_out=False)
            return ChatMessage.tool_result(call.id, text)

        duration_ms = int((perf_counter() - started) * 1000)
        await self._publish(
            PluginExecutionCompleted(
                plugin=call.name,
                call_id=call.id,
                duration_ms=duration_ms,
                result_preview=_preview(text),
            )
        )
        logger.debug("Plugin '{}' completed in {}ms", call.name, duration_ms)
        return ChatMessage.tool_result(call.id, text)

    async def aclose(self) -> None:
        """Release plugin resources (optional per-plugin ``aclose``). Idempotent."""
        plugins, self._plugins = dict(self._plugins), {}
        for name, plugin in plugins.items():
            closer = getattr(plugin, "aclose", None)
            if not callable(closer):
                continue
            try:
                await closer()
            except Exception:
                logger.opt(exception=True).warning("Plugin '{}' failed to close", name)

    async def _report_failure(self, call: ToolCall, error: str, *, timed_out: bool) -> None:
        logger.warning("Plugin call failed: {} ({})", call.name, error)
        await self._publish(
            PluginExecutionFailed(
                plugin=call.name, call_id=call.id, error=error, timed_out=timed_out
            )
        )

    async def _publish(self, event: Any) -> None:
        # Suppressed: shutdown may close the bus while a call is in flight.
        with contextlib.suppress(EventBusError):
            await self._bus.publish(event)


def _preview(text: str) -> str:
    text = text.replace("\n", " ")
    return text[:_PREVIEW_CHARS] + ("..." if len(text) > _PREVIEW_CHARS else "")
