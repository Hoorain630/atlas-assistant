"""LLM-backed conversation summarization for window compaction."""

from __future__ import annotations

from collections.abc import Sequence

from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage
from assistant.memory.short_term import Summarizer

_SYSTEM_PROMPT = (
    "You maintain a running summary of a conversation between a user and an "
    "assistant. Merge the new turns into the existing summary. Keep facts, "
    "names, numbers, decisions, and open questions; drop pleasantries. "
    "Write at most 200 words. Output only the updated summary."
)


def llm_summarizer(
    router: ModelRouter,
    *,
    provider: str | None = None,
    max_tokens: int = 512,
) -> Summarizer:
    """A :data:`Summarizer` that asks the configured LLM to merge summaries.

    Errors propagate to the caller - :class:`ShortTermMemory` catches them
    and falls back to plain compaction notes, so a summarization outage can
    never stall the conversation.
    """

    async def summarize(existing: str, dropped: Sequence[ChatMessage]) -> str:
        transcript = "\n".join(
            f"{message.role}: {message.content}" for message in dropped if message.content
        )
        request = [
            ChatMessage.system(_SYSTEM_PROMPT),
            ChatMessage.user(
                f"Existing summary (may be empty):\n{existing or '(none)'}\n\n"
                f"New turns to merge:\n{transcript}\n\nUpdated summary:"
            ),
        ]
        result = await router.generate(request, provider=provider, max_tokens=max_tokens)
        return result.message.content

    return summarize
