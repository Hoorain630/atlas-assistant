"""Router provider failover: retryable failures retry once on llm.fallback."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence

import pytest

from assistant.core.bus import EventBus
from assistant.core.config import LLMProviderSettings, LLMSettings
from assistant.core.errors import ConfigurationError
from assistant.llm.errors import ProviderError
from assistant.llm.router import ModelRouter
from assistant.llm.types import ChatChunk, ChatMessage, ChatResult, ToolSpec, Usage


class ScriptedProvider:
    def __init__(self, name: str, *, error: ProviderError | None = None) -> None:
        self.name = name
        self.model = f"{name}-model"
        self.error = error
        self.calls = 0

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return ChatResult(
            message=ChatMessage.assistant(f"answer from {self.name}"),
            model=self.model, provider=self.name, finish_reason="stop", usage=Usage(),
        )

    async def stream(self, *a: object, **k: object) -> AsyncIterator[ChatChunk]:
        raise AssertionError("not used")
        yield  # pragma: no cover

    async def aclose(self) -> None:
        pass


def _router(
    bus: EventBus,
    primary: ScriptedProvider,
    fallback: ScriptedProvider | None,
    *,
    fallback_name: str | None = "backup",
    fallback_factory_raises: bool = False,
) -> ModelRouter:
    providers = {"primary": LLMProviderSettings(type="groq", model="m")}
    if fallback_name:
        providers[fallback_name] = LLMProviderSettings(type="gemini", model="m")
    settings = LLMSettings(default="primary", fallback=fallback_name, providers=providers)

    def backup_factory(name: str, config: object) -> ScriptedProvider:
        if fallback_factory_raises:
            raise ConfigurationError("no API key for backup")
        assert fallback is not None
        return fallback

    factories = {"groq": lambda n, c: primary, "gemini": backup_factory}
    return ModelRouter(settings=settings, bus=bus, factories=factories)


def _rate_limited(name: str) -> ProviderError:
    return ProviderError("HTTP 429 daily cap", provider=name, retryable=True, status_code=429)


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


async def test_retryable_failure_fails_over(bus: EventBus) -> None:
    primary = ScriptedProvider("primary", error=_rate_limited("primary"))
    backup = ScriptedProvider("backup")
    router = _router(bus, primary, backup)

    result = await router.generate([ChatMessage.user("hi")])

    assert result.message.content == "answer from backup"
    assert primary.calls == 1 and backup.calls == 1


async def test_non_retryable_failure_does_not_fail_over(bus: EventBus) -> None:
    primary = ScriptedProvider(
        "primary", error=ProviderError("bad key", provider="primary", retryable=False)
    )
    backup = ScriptedProvider("backup")
    router = _router(bus, primary, backup)

    with pytest.raises(ProviderError, match="bad key"):
        await router.generate([ChatMessage.user("hi")])
    assert backup.calls == 0


async def test_no_fallback_configured_raises_original(bus: EventBus) -> None:
    primary = ScriptedProvider("primary", error=_rate_limited("primary"))
    router = _router(bus, primary, None, fallback_name=None)

    with pytest.raises(ProviderError, match="daily cap"):
        await router.generate([ChatMessage.user("hi")])


async def test_fallback_failure_raises_its_own_error(bus: EventBus) -> None:
    primary = ScriptedProvider("primary", error=_rate_limited("primary"))
    backup = ScriptedProvider(
        "backup", error=ProviderError("backup down", provider="backup", retryable=True)
    )
    router = _router(bus, primary, backup)

    with pytest.raises(ProviderError, match="backup down"):
        await router.generate([ChatMessage.user("hi")])
    assert backup.calls == 1  # tried once - no infinite chain


async def test_unusable_fallback_raises_original(bus: EventBus) -> None:
    primary = ScriptedProvider("primary", error=_rate_limited("primary"))
    router = _router(bus, primary, None, fallback_factory_raises=True)

    with pytest.raises(ProviderError, match="daily cap"):
        await router.generate([ChatMessage.user("hi")])


async def test_explicit_fallback_provider_does_not_loop(bus: EventBus) -> None:
    """A request already aimed at the fallback fails plainly (no self-retry)."""
    backup = ScriptedProvider("backup", error=_rate_limited("backup"))
    primary = ScriptedProvider("primary")
    router = _router(bus, primary, backup)

    with pytest.raises(ProviderError):
        await router.generate([ChatMessage.user("hi")], provider="backup")
    assert backup.calls == 1


def test_config_rejects_unknown_fallback() -> None:
    with pytest.raises(ValueError, match="llm.fallback"):
        LLMSettings(
            default="a",
            fallback="ghost",
            providers={"a": LLMProviderSettings(type="anthropic", model="m")},
        )