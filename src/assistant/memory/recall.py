"""Long-term memory recall as a context block, shared by chat surfaces."""

from __future__ import annotations

from loguru import logger

from assistant.llm.types import ChatMessage
from assistant.memory.long_term import LongTermMemory


async def recall_context(long_term: LongTermMemory | None, query: str) -> ChatMessage | None:
    """Relevant long-term memories as a system block; None if unavailable.

    Retrieval failures degrade to no recall - they must never block a turn.
    """
    if long_term is None:
        return None
    try:
        recalled = await long_term.recall(query)
    except Exception:
        logger.opt(exception=True).warning("Long-term memory recall failed; continuing without")
        return None
    if not recalled:
        return None
    lines = "\n".join(f"- [{r.item.kind}] {r.item.text}" for r in recalled)
    return ChatMessage.system(
        "Relevant long-term memories about the user (from prior conversations):\n" + lines
    )
