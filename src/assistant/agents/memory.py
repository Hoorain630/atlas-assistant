"""Memory agent: recall stored facts, or store new ones on request.

Uses the long-term semantic store directly. A light heuristic decides between
storing ("remember that ...") and recalling (everything else); background
consolidation still runs separately.
"""

from __future__ import annotations

from typing import Any

from assistant.agents.base import SpecialistAgent
from assistant.core.bus import EventBus
from assistant.memory.long_term import LongTermMemory

_STORE_TRIGGERS = ("remember", "note that", "don't forget", "keep in mind", "make a note")


class MemoryAgent(SpecialistAgent):
    name = "memory"

    def __init__(self, bus: EventBus, *, long_term: LongTermMemory | None) -> None:
        super().__init__(bus)
        self._long_term = long_term

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        if self._long_term is None:
            return "Long-term memory isn't enabled right now."
        text = instruction.strip()
        lowered = text.lower()
        if any(lowered.startswith(trigger) for trigger in _STORE_TRIGGERS):
            fact = _strip_trigger(text)
            if not fact:
                return "There was nothing to remember - tell me what to note."
            await self._long_term.store(text=fact, kind="fact", importance=0.7)
            return f"Got it - I'll remember that {fact}"
        recalled = await self._long_term.recall(text, limit=5)
        if not recalled:
            return "I don't have anything relevant stored about that yet."
        lines = "\n".join(f"- [{r.item.kind}] {r.item.text}" for r in recalled)
        return f"Here's what I remember:\n{lines}"


def _strip_trigger(text: str) -> str:
    lowered = text.lower()
    for trigger in _STORE_TRIGGERS:
        if lowered.startswith(trigger):
            remainder = text[len(trigger) :].lstrip(" ,:")
            for lead in ("that ", "to "):
                if remainder.lower().startswith(lead):
                    remainder = remainder[len(lead) :]
            return remainder.strip()
    return text.strip()
