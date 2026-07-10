"""Execution agent: the merged Tool + Execution worker.

Runs the LLM tool-calling loop against the safety-gated plugin registry, so
the model can open apps, manage files/windows, control the system, etc. -
every tool call still passes through the permission/confirmation gate. When
no tool is needed it simply answers, which makes it the general fallback.
"""

from __future__ import annotations

from typing import Any

from loguru import logger

from assistant.agents.base import SpecialistAgent
from assistant.agents.history import CONTEXT_KEY, context_block
from assistant.core.bus import EventBus
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage, ToolSpec
from assistant.plugins.registry import PluginRegistry

_SYSTEM_PROMPT = (
    "You are the execution agent for a Windows AI assistant. Carry out the user's "
    "request using your tools when an action is needed; otherwise answer directly. "
    "Be concise and plain-spoken. Never claim to have done something a tool did not "
    "confirm."
)


class ExecutionAgent(SpecialistAgent):
    name = "execution"

    def __init__(
        self,
        bus: EventBus,
        *,
        router: ModelRouter,
        registry: PluginRegistry,
        provider: str | None = None,
        max_rounds: int = 5,
        max_tokens: int = 1024,
    ) -> None:
        super().__init__(bus)
        self._router = router
        self._registry = registry
        self._provider = provider
        self._max_rounds = max_rounds
        self._max_tokens = max_tokens

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        tools: tuple[ToolSpec, ...] = self._registry.tool_specs()
        system = _SYSTEM_PROMPT
        history = str(context.get(CONTEXT_KEY, ""))
        if history:
            system += context_block(history)
        messages: list[ChatMessage] = [
            ChatMessage.system(system),
            ChatMessage.user(instruction),
        ]
        rounds = 0
        while True:
            try:
                result = await self._router.generate(
                    messages, provider=self._provider, tools=tools, max_tokens=self._max_tokens
                )
            except ProviderError:
                if tools:
                    # Some providers (e.g. Groq/Llama) intermittently emit a
                    # malformed tool call the API rejects. Degrade gracefully to
                    # a plain text answer instead of failing the whole turn.
                    logger.warning("tool-enabled generation failed; retrying without tools")
                    tools = ()
                    continue
                raise
            if result.finish_reason != "tool_calls" or not result.message.tool_calls:
                return result.message.content
            messages.append(result.message)
            for call in result.message.tool_calls:
                tool_message = await self._registry.execute(call)
                messages.append(tool_message)
            rounds += 1
            if rounds >= self._max_rounds:
                tools = ()  # force a text answer instead of looping forever
