"""Reusable non-streaming conversation turn (Phases 2-4).

Wraps session persistence, short-term rolling memory, long-term recall, and
a single LLM generation into one ``send(text) -> reply`` call. The console
REPL streams and runs tool rounds itself; this is the plain request/response
path other surfaces (voice) reuse without duplicating the memory wiring.
"""

from __future__ import annotations

from assistant.core.container import Container
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage
from assistant.memory.long_term import LongTermMemory
from assistant.memory.recall import recall_context
from assistant.memory.short_term import ShortTermMemory, Summarizer
from assistant.memory.summarizer import llm_summarizer

_TITLE_MAX_CHARS = 48


class Conversation:
    """One persistent conversation, driven a full turn at a time."""

    def __init__(
        self,
        *,
        router: ModelRouter,
        long_term: LongTermMemory | None,
        memory: ShortTermMemory,
        sessions: object,
        session_id: str,
        needs_title: bool,
        system_prompt: str,
        provider: str | None,
        max_tokens: int,
    ) -> None:
        self._router = router
        self._long_term = long_term
        self._memory = memory
        self._sessions = sessions
        self._session_id = session_id
        self._needs_title = needs_title
        self._system_prompt = system_prompt
        self._provider = provider
        self._max_tokens = max_tokens

    @classmethod
    async def create(
        cls,
        container: Container,
        *,
        system_prompt: str,
        provider: str | None = None,
        new_session: bool = False,
        max_tokens: int = 1024,
    ) -> Conversation:
        """Resume the latest session (or start a fresh one) and load memory."""
        settings = container.settings
        router = container.llm
        selected = router.provider(provider)  # resolve eagerly: surface key errors now

        summarizer: Summarizer | None = None
        if settings.memory.summarize_on_overflow:
            summarizer = llm_summarizer(
                router, provider=provider, max_tokens=settings.memory.summary_max_tokens
            )

        session = None if new_session else await container.sessions.latest()
        if session is None:
            session = await container.sessions.create(provider=selected.name)
        memory = await ShortTermMemory.load(
            session=session,
            sessions=container.sessions,
            messages=container.messages,
            settings=settings.memory,
            summarizer=summarizer,
        )
        return cls(
            router=router,
            long_term=container.long_term,
            memory=memory,
            sessions=container.sessions,
            session_id=session.id,
            needs_title=not session.title,
            system_prompt=system_prompt,
            provider=provider,
            max_tokens=max_tokens,
        )

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def has_history(self) -> bool:
        return self._memory.has_history

    async def send(self, text: str) -> str:
        """Persist the user turn, generate a reply, persist it, return the text.

        On a provider error the whole turn is rolled back so the stored
        transcript matches exactly what the model saw, and the error
        propagates for the caller to surface.
        """
        if self._needs_title:
            await self._sessions.rename(self._session_id, text[:_TITLE_MAX_CHARS])  # type: ignore[attr-defined]
            self._needs_title = False

        turn_started_at = self._memory.message_count
        await self._memory.remember(ChatMessage.user(text))
        await self._memory.compact()
        recall_block = await recall_context(self._long_term, text)

        request = self._memory.context(self._system_prompt)
        if recall_block is not None:
            request.insert(1, recall_block)  # right after the system prompt

        try:
            result = await self._router.generate(
                request, provider=self._provider, max_tokens=self._max_tokens
            )
        except ProviderError:
            while self._memory.message_count > turn_started_at:
                await self._memory.forget_last()
            raise

        await self._memory.remember(result.message)
        return result.message.content
