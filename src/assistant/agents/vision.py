"""Vision agent: screen understanding.

Delegates to the ``vision`` plugin through the registry (screenshot -> OCR ->
vision model), reusing the safety-gated capability rather than reaching into
another agent. If the vision plugin isn't available the registry returns a
clean error string, which the agent passes through.
"""

from __future__ import annotations

from typing import Any

from assistant.agents.base import SpecialistAgent, new_id
from assistant.core.bus import EventBus
from assistant.llm.types import ToolCall
from assistant.plugins.registry import PluginRegistry


class VisionAgent(SpecialistAgent):
    name = "vision"

    def __init__(self, bus: EventBus, *, registry: PluginRegistry) -> None:
        super().__init__(bus)
        self._registry = registry

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        call = ToolCall(
            id=new_id(),
            name="vision",
            arguments={"action": "describe", "instruction": instruction},
        )
        result = await self._registry.execute(call)
        return result.content
