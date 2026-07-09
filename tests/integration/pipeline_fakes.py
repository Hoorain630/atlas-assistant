"""Fakes + builders for end-to-end pipeline tests (uniquely named, import-safe)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from assistant.agents.coordinator import CoordinatorAgent, Route
from assistant.agents.execution import ExecutionAgent
from assistant.agents.pipeline import AgentPipeline
from assistant.core.bus import EventBus
from assistant.llm.types import ChatMessage, ChatResult, ToolCall, ToolSpec, Usage
from assistant.plugins.api import PluginMetadata
from assistant.plugins.registry import PluginRegistry


class AlwaysExecution:
    """Classifier that routes everything to the execution agent (no LLM)."""

    async def classify(self, text: str) -> Route:
        return Route("execution", "test")


class ScriptedToolRouter:
    """Drives one tool round then a final answer, like a real tool-calling LLM."""

    def __init__(self, *, tool_name: str, tool_args: Mapping[str, Any], final_text: str) -> None:
        self._tool_name = tool_name
        self._tool_args = tool_args
        self._final_text = final_text
        self.calls = 0
        self.saw_tool_result: str | None = None

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.calls += 1
        if self.calls == 1:
            call = ToolCall(id="c1", name=self._tool_name, arguments=dict(self._tool_args))
            return _result(ChatMessage.assistant("", tool_calls=(call,)), "tool_calls")
        for message in messages:
            if message.role == "tool":
                self.saw_tool_result = message.content
        return _result(ChatMessage.assistant(self._final_text), "stop")


class StubEchoPlugin:
    """A minimal, no-permission plugin that echoes its argument back."""

    metadata = PluginMetadata(
        name="echo", description="Echo the given text back.", permissions=(), risk="safe"
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
        "additionalProperties": False,
    }

    def __init__(self) -> None:
        self.calls: list[Mapping[str, Any]] = []

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        self.calls.append(arguments)
        return f"echoed: {arguments.get('text', '')}"


def build_text_pipeline(
    bus: EventBus, router: Any, *, plugin: Any
) -> tuple[AgentPipeline, PluginRegistry]:
    """A real Coordinator+Execution pipeline over a real registry + one plugin."""
    registry = PluginRegistry(bus=bus)
    registry.register(plugin)
    agents = [
        CoordinatorAgent(bus, AlwaysExecution()),
        ExecutionAgent(bus, router=router, registry=registry),
    ]
    return AgentPipeline(bus, agents), registry


def _result(message: ChatMessage, finish: Any) -> ChatResult:
    return ChatResult(
        message=message, model="m", provider="fake", finish_reason=finish, usage=Usage()
    )
