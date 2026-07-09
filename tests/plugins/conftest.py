"""Shared fixtures for plugin tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path
from typing import TypeVar

import pytest

from assistant.core.bus import EventBus
from assistant.core.config import AppSettings
from assistant.database.engine import Database
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatMessage, ChatResult, ToolSpec, Usage
from assistant.plugins.api import PluginServices

T = TypeVar("T")


class FakeRouter:
    """Records the messages it's asked to generate from; returns a canned reply."""

    def __init__(self, reply: str = "generated text") -> None:
        self.reply = reply
        self.system = ""
        self.user = ""

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.system = messages[0].content
        self.user = messages[-1].content
        return ChatResult(
            message=ChatMessage.assistant(self.reply),
            model="fake",
            provider="fake",
            finish_reason="stop",
            usage=Usage(),
        )


class InlineRunner:
    """A CommandRunner that runs callables inline - no STA thread in tests.

    Automation plugins delegate OS work to a runner; substituting this one
    (with the OS facade monkeypatched) exercises the plugin logic without
    touching a real backend.
    """

    async def run(self, fn: Callable[[], T]) -> T:
        return fn()


@pytest.fixture
def runner() -> InlineRunner:
    return InlineRunner()


@pytest.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    database = Database(tmp_path / "plugins.db")
    await database.open()
    yield database
    await database.close()


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


@pytest.fixture
def services(db: Database, bus: EventBus) -> PluginServices:
    settings = AppSettings()
    return PluginServices(
        settings=settings,
        db=db,
        bus=bus,
        llm=ModelRouter(settings=settings.llm, bus=bus),
    )
