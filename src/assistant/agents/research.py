"""Research agent - stub until Phase 15.

Real web search / retrieval lands in Phase 15. For now it answers from the
model's own knowledge and is explicit that it cannot fetch live or current
information (weather, news, prices, etc.), so it never fakes freshness.
"""

from __future__ import annotations

from typing import Any

from assistant.agents.base import SpecialistAgent
from assistant.core.bus import EventBus
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage

_SYSTEM_PROMPT = (
    "You are the research agent for a Windows AI assistant. You do NOT yet have web "
    "search or any live data source (that arrives in a later version). Answer from your "
    "general knowledge, and when the user asks for current or real-time information "
    "(today's weather, latest news, live prices, etc.), say plainly that you can't fetch "
    "live data yet and offer what general context you can. Be concise."
)


class ResearchAgent(SpecialistAgent):
    name = "research"

    def __init__(
        self,
        bus: EventBus,
        *,
        router: ModelRouter,
        provider: str | None = None,
        max_tokens: int = 512,
    ) -> None:
        super().__init__(bus)
        self._router = router
        self._provider = provider
        self._max_tokens = max_tokens

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        result = await self._router.generate(
            [ChatMessage.system(_SYSTEM_PROMPT), ChatMessage.user(instruction)],
            provider=self._provider,
            max_tokens=self._max_tokens,
        )
        return result.message.content
