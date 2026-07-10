"""Research agent - real multi-source research via the web ResearchEngine.

Runs several searches, reads the top results, and returns a cited synthesis.
If the web backends aren't available (or a search is rate-limited), it
degrades to a model-knowledge answer that's explicit it couldn't fetch live
sources - so a turn never hard-fails.
"""

from __future__ import annotations

from typing import Any

from loguru import logger

from assistant.agents.base import SpecialistAgent
from assistant.agents.history import CONTEXT_KEY, context_block
from assistant.core.bus import EventBus
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage
from assistant.web.errors import WebError
from assistant.web.research import ResearchEngine

_FALLBACK_PROMPT = (
    "You are the research agent for a Windows AI assistant. Live web search was "
    "unavailable for this request. Answer from your general knowledge and say plainly "
    "when you can't provide current or real-time information. Be concise."
)


class ResearchAgent(SpecialistAgent):
    name = "research"

    def __init__(
        self,
        bus: EventBus,
        *,
        router: ModelRouter,
        engine: ResearchEngine | None = None,
        provider: str | None = None,
        max_tokens: int = 512,
    ) -> None:
        super().__init__(bus)
        self._router = router
        self._engine = engine
        self._provider = provider
        self._max_tokens = max_tokens

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        if self._engine is not None:
            try:
                # NOTE: the engine searches the literal instruction - an
                # elliptical follow-up ("and tomorrow?") searches poorly; query
                # rewriting from history is a future step.
                return await self._engine.research(instruction)
            except WebError as exc:
                logger.warning("Research engine unavailable ({}); using model knowledge", exc)
        system = _FALLBACK_PROMPT
        history = str(context.get(CONTEXT_KEY, ""))
        if history:
            system += context_block(history)
        result = await self._router.generate(
            [ChatMessage.system(system), ChatMessage.user(instruction)],
            provider=self._provider,
            max_tokens=self._max_tokens,
        )
        return result.message.content
