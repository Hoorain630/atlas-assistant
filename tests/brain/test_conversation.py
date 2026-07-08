"""Conversation (Phases 2-4 turn): persistence, reply, and rollback."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest

from assistant.brain.conversation import Conversation
from assistant.core.config import MemorySettings
from assistant.database.engine import Database
from assistant.database.repositories import MessageRepository, SessionRepository
from assistant.llm.errors import ProviderError
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.memory.short_term import ShortTermMemory


class FakeRouter:
    def __init__(self, reply: str = "hi there", error: ProviderError | None = None) -> None:
        self.reply = reply
        self.error = error
        self.requests: list[list[ChatMessage]] = []

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.requests.append(list(messages))
        if self.error is not None:
            raise self.error
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="fake",
            provider="fake",
            finish_reason="stop",
            usage=Usage(),
        )


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "conv.db")
    await database.open()
    yield database
    await database.close()


async def _conversation(
    db: Database, router: FakeRouter, *, title: str = ""
) -> tuple[Conversation, SessionRepository, MessageRepository, str]:
    sessions, messages = SessionRepository(db), MessageRepository(db)
    session = await sessions.create(title=title)
    memory = await ShortTermMemory.load(
        session=session,
        sessions=sessions,
        messages=messages,
        settings=MemorySettings(),
        summarizer=None,
    )
    convo = Conversation(
        router=router,  # type: ignore[arg-type]
        long_term=None,
        memory=memory,
        sessions=sessions,
        session_id=session.id,
        needs_title=not session.title,
        system_prompt="You are a test assistant.",
        provider=None,
        max_tokens=256,
    )
    return convo, sessions, messages, session.id


async def test_send_returns_reply_and_persists_both_turns(db: Database) -> None:
    router = FakeRouter("the answer is 42")
    convo, _sessions, messages, session_id = await _conversation(db, router)

    reply = await convo.send("what is the answer?")

    assert reply == "the answer is 42"
    stored = await messages.list_after(session_id)
    roles = [m.role for m in stored]
    assert roles == ["user", "assistant"]
    assert stored[0].content == "what is the answer?"
    assert stored[1].content == "the answer is 42"
    # The system prompt led the request the model actually saw.
    assert router.requests[0][0].role == "system"


async def test_first_send_titles_the_session(db: Database) -> None:
    router = FakeRouter()
    convo, sessions, _messages, session_id = await _conversation(db, router)

    await convo.send("remember the milk please")

    session = await sessions.get(session_id)
    assert session is not None
    assert session.title == "remember the milk please"


async def test_provider_error_rolls_back_the_turn(db: Database) -> None:
    router = FakeRouter(error=ProviderError("boom", provider="fake"))
    convo, _sessions, messages, session_id = await _conversation(db, router)

    with pytest.raises(ProviderError):
        await convo.send("this should not persist")

    # Neither the user nor an assistant message survives a failed turn.
    stored = await messages.list_after(session_id)
    assert stored == []


async def test_context_carries_across_turns(db: Database) -> None:
    router = FakeRouter("ok")
    convo, _sessions, _messages, _id = await _conversation(db, router)

    await convo.send("first")
    await convo.send("second")

    # Second request includes the first exchange (system + 3 prior + new user).
    second_request = router.requests[1]
    contents = [m.content for m in second_request]
    assert "first" in contents
    assert "ok" in contents
    assert "second" in contents
