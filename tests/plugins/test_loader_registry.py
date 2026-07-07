"""Loader and registry tests: discovery, validation, safe dispatch, events."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from assistant.core.bus import EventBus
from assistant.llm.types import ToolCall
from assistant.plugins.api import PluginMetadata, PluginServices
from assistant.plugins.events import (
    PluginExecutionCompleted,
    PluginExecutionFailed,
    PluginExecutionStarted,
)
from assistant.plugins.loader import load_builtin_plugins
from assistant.plugins.registry import PluginRegistry

_SCHEMA: Mapping[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}


class DummyPlugin:
    def __init__(
        self,
        name: str = "dummy",
        *,
        result: str = "ok",
        delay: float = 0.0,
        error: Exception | None = None,
    ) -> None:
        self.metadata = PluginMetadata(name=name, description="test plugin")
        self.parameters = dict(_SCHEMA)
        self._result = result
        self._delay = delay
        self._error = error
        self.closed = False

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return self._result

    async def aclose(self) -> None:
        self.closed = True


async def _collect(bus: EventBus, event_type: type) -> list:
    seen: list = []

    async def handler(event: object) -> None:
        seen.append(event)

    bus.subscribe(event_type, handler)  # type: ignore[arg-type]
    return seen


def test_loader_discovers_the_builtin_plugins(services: PluginServices) -> None:
    plugins = load_builtin_plugins(services)
    names = {plugin.metadata.name for plugin in plugins}
    assert {"calculator", "timer", "notes"} <= names


def test_loaded_plugins_register_and_expose_tool_specs(
    services: PluginServices, bus: EventBus
) -> None:
    registry = PluginRegistry(bus=bus)
    for plugin in load_builtin_plugins(services):
        registry.register(plugin)

    specs = {spec.name: spec for spec in registry.tool_specs()}
    assert {"calculator", "timer", "notes"} <= set(specs)
    for spec in specs.values():
        assert spec.description
        assert spec.parameters["type"] == "object"


def test_register_rejects_duplicates_and_invalid_plugins(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    registry.register(DummyPlugin("valid_name"))

    with pytest.raises(ValueError, match="already registered"):
        registry.register(DummyPlugin("valid_name"))
    with pytest.raises(ValueError, match="snake_case"):
        registry.register(DummyPlugin("Bad-Name"))

    schemaless = DummyPlugin("schemaless")
    schemaless.parameters = {"type": "array"}
    with pytest.raises(ValueError, match="JSON Schema object"):
        registry.register(schemaless)


async def test_execute_returns_tool_result_and_publishes_events(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    registry.register(DummyPlugin(result="the answer"))
    started = await _collect(bus, PluginExecutionStarted)
    completed = await _collect(bus, PluginExecutionCompleted)

    message = await registry.execute(ToolCall(id="call-1", name="dummy", arguments={}))
    await asyncio.sleep(0.05)  # let bus workers drain

    assert message.role == "tool"
    assert message.tool_call_id == "call-1"
    assert message.content == "the answer"
    assert len(started) == 1 and started[0].plugin == "dummy"
    assert len(completed) == 1 and completed[0].result_preview == "the answer"


async def test_execute_unknown_tool_is_an_error_result(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    registry.register(DummyPlugin("known"))
    failed = await _collect(bus, PluginExecutionFailed)

    message = await registry.execute(ToolCall(id="c", name="nope", arguments={}))
    await asyncio.sleep(0.05)

    assert message.content.startswith("ERROR: unknown tool 'nope'")
    assert "known" in message.content  # tells the model what IS available
    assert len(failed) == 1


async def test_execute_wraps_plugin_exceptions(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    registry.register(DummyPlugin(error=RuntimeError("boom")))
    failed = await _collect(bus, PluginExecutionFailed)

    message = await registry.execute(ToolCall(id="c", name="dummy", arguments={}))
    await asyncio.sleep(0.05)

    assert message.content == "ERROR: tool 'dummy' failed: boom"
    assert len(failed) == 1 and failed[0].timed_out is False


async def test_execute_times_out_hung_plugins(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus, timeout_seconds=0.05)
    registry.register(DummyPlugin(delay=5.0))
    failed = await _collect(bus, PluginExecutionFailed)

    message = await registry.execute(ToolCall(id="c", name="dummy", arguments={}))
    await asyncio.sleep(0.05)

    assert "timed out" in message.content
    assert len(failed) == 1 and failed[0].timed_out is True


async def test_aclose_closes_plugins(bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    plugin = DummyPlugin()
    registry.register(plugin)

    await registry.aclose()

    assert plugin.closed is True
    assert registry.names == ()
