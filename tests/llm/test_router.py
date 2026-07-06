"""ModelRouter unit tests: selection, laziness, and event-bus reporting."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence

import pytest

from assistant.core.bus import EventBus
from assistant.core.config import LLMProviderSettings, LLMSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.errors import ProviderError
from assistant.llm.events import LLMRequestCompleted, LLMRequestFailed
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatChunk, ChatMessage, ChatResult, ToolSpec, Usage


class FakeProvider:
    """In-memory LLMProvider used to isolate router behavior."""

    def __init__(self, name: str, *, fail: bool = False) -> None:
        self.name = name
        self.model = "fake-model"
        self.fail = fail
        self.closed = False

    def _result(self) -> ChatResult:
        return ChatResult(
            message=ChatMessage.assistant("ok"),
            model=self.model,
            provider=self.name,
            finish_reason="stop",
            usage=Usage(input_tokens=3, output_tokens=2),
        )

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        if self.fail:
            raise ProviderError("boom", provider=self.name, retryable=True)
        return self._result()

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        if self.fail:
            raise ProviderError("boom", provider=self.name, retryable=True)
        yield ChatChunk(text="ok")
        yield ChatChunk(result=self._result())

    async def aclose(self) -> None:
        self.closed = True


def make_router(bus: EventBus, provider: FakeProvider) -> ModelRouter:
    settings = LLMSettings(
        default="fake",
        providers={"fake": LLMProviderSettings(type="anthropic", model="fake-model")},
    )
    factories = {"anthropic": lambda name, config: provider}
    return ModelRouter(settings=settings, bus=bus, factories=factories)


async def _collect_one(bus: EventBus, event_type: type) -> asyncio.Future:
    loop = asyncio.get_running_loop()
    future: asyncio.Future = loop.create_future()

    async def handler(event: object) -> None:
        if not future.done():
            future.set_result(event)

    bus.subscribe(event_type, handler)  # type: ignore[arg-type]
    return future


async def test_generate_publishes_completed_event() -> None:
    bus = EventBus()
    provider = FakeProvider("fake")
    router = make_router(bus, provider)
    future = await _collect_one(bus, LLMRequestCompleted)

    result = await router.generate([ChatMessage.user("hi")])
    event = await asyncio.wait_for(future, timeout=1.0)

    assert result.message.content == "ok"
    assert isinstance(event, LLMRequestCompleted)
    assert event.provider == "fake"
    assert event.input_tokens == 3
    assert event.output_tokens == 2
    assert event.streamed is False
    await bus.aclose()


async def test_stream_publishes_completed_event_with_usage() -> None:
    bus = EventBus()
    router = make_router(bus, FakeProvider("fake"))
    future = await _collect_one(bus, LLMRequestCompleted)

    texts = [chunk.text async for chunk in router.stream([ChatMessage.user("hi")]) if chunk.text]
    event = await asyncio.wait_for(future, timeout=1.0)

    assert texts == ["ok"]
    assert isinstance(event, LLMRequestCompleted)
    assert event.streamed is True
    assert event.output_tokens == 2
    await bus.aclose()


async def test_failure_publishes_failed_event_and_reraises() -> None:
    bus = EventBus()
    router = make_router(bus, FakeProvider("fake", fail=True))
    future = await _collect_one(bus, LLMRequestFailed)

    with pytest.raises(ProviderError):
        await router.generate([ChatMessage.user("hi")])
    event = await asyncio.wait_for(future, timeout=1.0)

    assert isinstance(event, LLMRequestFailed)
    assert event.retryable is True
    await bus.aclose()


async def test_unknown_provider_is_a_configuration_error() -> None:
    bus = EventBus()
    router = make_router(bus, FakeProvider("fake"))

    with pytest.raises(ConfigurationError, match="unknown LLM provider"):
        router.provider("nope")
    await bus.aclose()


async def test_providers_are_lazy_and_closed_once_built() -> None:
    bus = EventBus()
    provider = FakeProvider("fake")
    built: list[str] = []

    settings = LLMSettings(
        default="fake",
        providers={"fake": LLMProviderSettings(type="anthropic", model="fake-model")},
    )

    def factory(name: str, config: LLMProviderSettings) -> FakeProvider:
        built.append(name)
        return provider

    router = ModelRouter(settings=settings, bus=bus, factories={"anthropic": factory})
    assert built == []  # nothing constructed until first use

    router.provider()
    router.provider()
    assert built == ["fake"]  # constructed exactly once

    await router.aclose()
    assert provider.closed is True
    with pytest.raises(RuntimeError):
        router.provider()
    await bus.aclose()
