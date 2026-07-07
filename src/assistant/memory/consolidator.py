"""Consolidation: condense idle conversations into durable long-term memories.

The job scans sessions that were never consolidated and have been idle long
enough, asks an extractor (LLM-backed in production, injectable for tests)
for durable items - facts, preferences, projects, tasks, goals, each with
an importance score - and stores them in :class:`LongTermMemory`. A failed
extraction leaves the session unmarked so a later run retries it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from loguru import logger

from assistant.core.config import LongTermMemorySettings
from assistant.database.repositories import MessageRepository, SessionRepository
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage
from assistant.memory.long_term import LongTermMemory
from assistant.models.conversation import Session
from assistant.models.memory import MEMORY_KINDS, MemoryKind


@dataclass(frozen=True, kw_only=True)
class ExtractedItem:
    """One durable memory proposed by the extractor."""

    text: str
    kind: MemoryKind
    importance: float


Extractor = Callable[[str], Awaitable[list[ExtractedItem]]]
"""Turns a conversation transcript into durable memory items."""

_MIN_TURNS_WORTH_CONSOLIDATING = 2

_EXTRACTION_SYSTEM_PROMPT = (
    "You extract durable long-term memories from a conversation transcript "
    "between a user and their assistant. Return ONLY a JSON array. Each "
    'element: {"kind": "fact" | "preference" | "project" | "task" | "goal", '
    '"text": "<one self-contained sentence>", "importance": <0.0-1.0>}. '
    "Extract only information still worth knowing weeks from now: stable "
    "facts about the user, their preferences, ongoing projects, tasks they "
    "must do, and goals. No pleasantries, no one-off trivia. Importance: "
    "1.0 = identity-defining, 0.5 = useful context, 0.2 = marginal. "
    "Return [] if nothing qualifies."
)


class Consolidator:
    """Runs the condense-idle-sessions job."""

    def __init__(
        self,
        *,
        sessions: SessionRepository,
        messages: MessageRepository,
        long_term: LongTermMemory,
        settings: LongTermMemorySettings,
        extractor: Extractor,
    ) -> None:
        self._sessions = sessions
        self._messages = messages
        self._long_term = long_term
        self._settings = settings
        self._extractor = extractor

    async def run_once(
        self,
        *,
        now: datetime | None = None,
        exclude_ids: Iterable[str] = (),
    ) -> int:
        """Consolidate every eligible idle session; returns items stored."""
        moment = now or datetime.now(UTC)
        cutoff = moment - timedelta(minutes=self._settings.consolidate_after_idle_minutes)
        excluded = set(exclude_ids)

        stored_total = 0
        for session in await self._sessions.list_idle_unconsolidated(before=cutoff):
            if session.id in excluded:
                continue
            stored_total += await self._consolidate(session)
        return stored_total

    async def _consolidate(self, session: Session) -> int:
        transcript = await self._transcript(session)
        if transcript is None:
            # Nothing worth extracting; mark it so we never rescan it.
            await self._sessions.mark_consolidated(session.id)
            return 0

        try:
            items = await self._extractor(transcript)
        except Exception:
            # Leave the session unmarked - a later run retries it.
            logger.opt(exception=True).warning(
                "Memory extraction failed for session {}; will retry later", session.id
            )
            return 0

        stored = 0
        for item in items:
            await self._long_term.store(
                text=item.text,
                kind=item.kind,
                importance=item.importance,
                source_session_id=session.id,
            )
            stored += 1
        await self._sessions.mark_consolidated(session.id)
        logger.info(
            "Consolidated session '{}' into {} long-term memories",
            session.title or session.id[:8],
            stored,
        )
        return stored

    async def _transcript(self, session: Session) -> str | None:
        """The session as extraction input, or None if too thin to bother."""
        stored = await self._messages.list_after(session.id)
        conversational = [m for m in stored if m.role in ("user", "assistant") and m.content]
        if len(conversational) < _MIN_TURNS_WORTH_CONSOLIDATING and not session.summary:
            return None
        parts: list[str] = []
        if session.summary:
            parts.append(f"(summary of earlier turns)\n{session.summary}")
        parts.extend(f"{m.role}: {m.content}" for m in conversational)
        return "\n".join(parts)


def llm_extractor(
    router: ModelRouter,
    *,
    provider: str | None = None,
    max_tokens: int = 1024,
) -> Extractor:
    """An :data:`Extractor` that asks the configured LLM for JSON items."""

    async def extract(transcript: str) -> list[ExtractedItem]:
        result = await router.generate(
            [
                ChatMessage.system(_EXTRACTION_SYSTEM_PROMPT),
                ChatMessage.user(transcript),
            ],
            provider=provider,
            max_tokens=max_tokens,
        )
        return parse_extracted_items(result.message.content)

    return extract


def parse_extracted_items(raw: str) -> list[ExtractedItem]:
    """Parse the extractor LLM's reply, tolerating code fences.

    Malformed elements are skipped with a warning; a reply that is not a
    JSON array at all raises ``ValueError`` (the caller treats that as a
    failed extraction and retries later).
    """
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"extractor returned invalid JSON: {raw[:200]!r}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"extractor must return a JSON array, got: {raw[:200]!r}")

    items: list[ExtractedItem] = []
    elements: list[Any] = parsed
    for element in elements:
        if not isinstance(element, dict):
            logger.warning("Skipping non-object memory element: {!r}", element)
            continue
        kind = str(element.get("kind", "")).lower()
        text_value = str(element.get("text", "")).strip()
        if kind not in MEMORY_KINDS or not text_value:
            logger.warning("Skipping malformed memory element: {!r}", element)
            continue
        try:
            importance = float(element.get("importance", 0.5))
        except (TypeError, ValueError):
            importance = 0.5
        items.append(
            ExtractedItem(
                text=text_value,
                kind=cast("MemoryKind", kind),
                importance=min(1.0, max(0.0, importance)),
            )
        )
    return items
