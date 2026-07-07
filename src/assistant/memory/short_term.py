"""Short-term memory: a persisted, token-budgeted rolling context window.

Every turn is written to SQLite immediately (crash-safe transcript). The
in-memory window holds the turns that still fit the estimated-token budget;
when it overflows, the oldest turns are folded into a rolling summary and
the session's ``summary_through_seq`` watermark advances - so a resumed
session reloads exactly the un-summarized tail. Compaction never deletes
rows; the full transcript stays queryable forever.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from loguru import logger

from assistant.core.config import MemorySettings
from assistant.database.repositories import MessageRepository, SessionRepository
from assistant.llm.types import ChatMessage
from assistant.memory.tokens import estimate_message_tokens, estimate_text_tokens
from assistant.models.conversation import Session, StoredMessage

Summarizer = Callable[[str, Sequence[ChatMessage]], Awaitable[str]]
"""Merges dropped turns into an existing summary; returns the new summary."""

_FALLBACK_LINE_CHARS = 160
_FALLBACK_SUMMARY_CHARS = 4000


class ShortTermMemory:
    """Rolling context window over one persisted session."""

    def __init__(
        self,
        *,
        session: Session,
        sessions: SessionRepository,
        messages: MessageRepository,
        settings: MemorySettings,
        summarizer: Summarizer | None = None,
    ) -> None:
        self._session_id = session.id
        self._summary = session.summary
        self._through_seq = session.summary_through_seq
        self._sessions = sessions
        self._messages = messages
        self._settings = settings
        self._summarizer = summarizer
        self._window: list[StoredMessage] = []

    @classmethod
    async def load(
        cls,
        *,
        session: Session,
        sessions: SessionRepository,
        messages: MessageRepository,
        settings: MemorySettings,
        summarizer: Summarizer | None = None,
    ) -> ShortTermMemory:
        """Rebuild the window from storage: only turns after the summary watermark."""
        memory = cls(
            session=session,
            sessions=sessions,
            messages=messages,
            settings=settings,
            summarizer=summarizer,
        )
        memory._window = await messages.list_after(
            session.id, after_seq=session.summary_through_seq
        )
        return memory

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def message_count(self) -> int:
        """Turns currently in the window (not the full stored transcript)."""
        return len(self._window)

    @property
    def has_history(self) -> bool:
        return bool(self._window) or bool(self._summary)

    def context(self, system_prompt: str) -> list[ChatMessage]:
        """The messages to send: system prompt, summary (if any), recent turns."""
        out = [ChatMessage.system(system_prompt)]
        if self._summary:
            out.append(
                ChatMessage.system(
                    "Summary of the earlier conversation (older turns were compacted):\n"
                    + self._summary
                )
            )
        out.extend(stored.to_chat() for stored in self._window)
        return out

    def context_tokens(self) -> int:
        """Estimated tokens of summary + window (excludes the fixed system prompt)."""
        total = estimate_text_tokens(self._summary)
        for stored in self._window:
            total += estimate_message_tokens(stored.to_chat())
        return total

    async def remember(self, message: ChatMessage) -> StoredMessage:
        """Persist one turn and append it to the window."""
        stored = await self._messages.add(self._session_id, message)
        await self._sessions.touch(self._session_id)
        self._window.append(stored)
        return stored

    async def forget_last(self) -> None:
        """Undo the most recent turn (e.g. after a failed request) - window and DB."""
        if not self._window:
            return
        stored = self._window.pop()
        await self._messages.delete(stored.id)

    async def compact(self) -> bool:
        """Enforce the token budget; returns True if anything was compacted.

        Oldest turns are dropped from the window (never from storage) and
        folded into the rolling summary; the watermark advances so a resume
        does not re-load them.
        """
        budget = self._settings.max_context_tokens
        if self.context_tokens() <= budget:
            return False

        keep = self._settings.min_recent_messages
        dropped: list[StoredMessage] = []
        while self.context_tokens() > budget and len(self._window) > keep:
            dropped.append(self._window.pop(0))
        if not dropped:
            return False

        self._summary = await self._summarize(
            self._summary, [stored.to_chat() for stored in dropped]
        )
        self._through_seq = dropped[-1].seq
        await self._sessions.set_summary(
            self._session_id, self._summary, through_seq=self._through_seq
        )
        logger.debug(
            "Compacted session {}: folded {} turns into summary (through seq {})",
            self._session_id,
            len(dropped),
            self._through_seq,
        )
        return True

    async def _summarize(self, existing: str, dropped: Sequence[ChatMessage]) -> str:
        if self._summarizer is not None:
            try:
                summary = (await self._summarizer(existing, dropped)).strip()
                if summary:
                    return summary
                logger.warning("Summarizer returned empty text; using fallback summary")
            except Exception:
                # Compaction must never lose turns because summarization failed.
                logger.opt(exception=True).warning(
                    "Summarizer failed; falling back to plain compaction notes"
                )
        return _fallback_summary(existing, dropped)


def _fallback_summary(existing: str, dropped: Sequence[ChatMessage]) -> str:
    """Cheap, LLM-free compaction: one clipped line per dropped turn."""
    lines = [existing] if existing else []
    for message in dropped:
        text = message.content.replace("\n", " ").strip()
        if not text:
            continue
        clipped = text[:_FALLBACK_LINE_CHARS] + ("..." if len(text) > _FALLBACK_LINE_CHARS else "")
        lines.append(f"{message.role}: {clipped}")
    combined = "\n".join(lines)
    return combined[-_FALLBACK_SUMMARY_CHARS:]
