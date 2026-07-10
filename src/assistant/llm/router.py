"""Config-driven front door to all LLM providers.

Callers ask the router, never an adapter: provider selection comes from
``llm.default`` / ``llm.providers`` in configuration, providers are built
lazily on first use (so unused providers never demand API keys), and every
request outcome is published on the event bus for observability.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Mapping, Sequence
from time import perf_counter

from loguru import logger

from assistant.core.bus import EventBus
from assistant.core.config import LLMSettings
from assistant.core.errors import ConfigurationError, EventBusError
from assistant.llm.adapters import PROVIDER_FACTORIES, ProviderFactory
from assistant.llm.errors import ProviderError
from assistant.llm.events import LLMRequestCompleted, LLMRequestFailed
from assistant.llm.provider import LLMProvider
from assistant.llm.types import ChatChunk, ChatMessage, ChatResult, ToolSpec, Usage


class ModelRouter:
    """Selects, lazily constructs, and observes LLM providers."""

    def __init__(
        self,
        *,
        settings: LLMSettings,
        bus: EventBus,
        factories: Mapping[str, ProviderFactory] | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._factories = dict(PROVIDER_FACTORIES if factories is None else factories)
        self._providers: dict[str, LLMProvider] = {}
        self._closed = False

    @property
    def default_provider(self) -> str:
        """Name of the provider used when no explicit name is given."""
        return self._settings.default

    def provider(self, name: str | None = None) -> LLMProvider:
        """Return the named provider (default when ``None``), building it lazily.

        Raises:
            ConfigurationError: Unknown name, unsupported type, or missing API key.
            RuntimeError: The router has been closed.
        """
        if self._closed:
            raise RuntimeError("ModelRouter is closed")
        key = name or self._settings.default
        if key not in self._settings.providers:
            available = ", ".join(sorted(self._settings.providers)) or "(none)"
            raise ConfigurationError(
                f"unknown LLM provider {key!r}; configured providers: {available}"
            )
        if key not in self._providers:
            config = self._settings.providers[key]
            factory = self._factories.get(config.type)
            if factory is None:
                raise ConfigurationError(
                    f"LLM provider {key!r} has unsupported type {config.type!r}"
                )
            self._providers[key] = factory(key, config)
            logger.debug(
                "Initialized LLM provider '{}' (type={}, model={})",
                key,
                config.type,
                config.model,
            )
        return self._providers[key]

    async def generate(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> ChatResult:
        """Non-streaming completion via the selected provider.

        If the request fails retryably (rate limit / timeout / 5xx) and
        ``llm.fallback`` names a different, usable provider, the request is
        retried once there. (Streaming has no failover - chunks may already
        have been consumed by the caller.)
        """
        selected = self.provider(provider)
        started = perf_counter()
        try:
            result = await selected.generate(messages, tools=tools, max_tokens=max_tokens)
        except ProviderError as exc:
            await self._report_failure(selected, exc)
            fallback = self._fallback_for(selected, exc)
            if fallback is None:
                raise
            logger.warning(
                "Provider '{}' failed retryably ({}); failing over to '{}'",
                selected.name,
                str(exc)[:120],
                fallback.name,
            )
            started = perf_counter()
            try:
                result = await fallback.generate(messages, tools=tools, max_tokens=max_tokens)
            except ProviderError as exc2:
                await self._report_failure(fallback, exc2)
                raise
            await self._report_success(fallback, result.usage, started, streamed=False)
            return result
        await self._report_success(selected, result.usage, started, streamed=False)
        return result

    def _fallback_for(self, failed: LLMProvider, exc: ProviderError) -> LLMProvider | None:
        """The failover provider for this failure, or None."""
        name = self._settings.fallback
        if name is None or not exc.retryable or name == failed.name:
            return None
        try:
            return self.provider(name)
        except ConfigurationError:
            logger.opt(exception=True).warning(
                "llm.fallback '{}' is not usable (missing key?); not failing over", name
            )
            return None

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        provider: str | None = None,
        tools: Sequence[ToolSpec] = (),
        max_tokens: int | None = None,
    ) -> AsyncIterator[ChatChunk]:
        """Streaming completion via the selected provider."""
        selected = self.provider(provider)
        started = perf_counter()
        usage = Usage()
        try:
            async for chunk in selected.stream(messages, tools=tools, max_tokens=max_tokens):
                if chunk.result is not None:
                    usage = chunk.result.usage
                yield chunk
        except ProviderError as exc:
            await self._report_failure(selected, exc)
            raise
        await self._report_success(selected, usage, started, streamed=True)

    async def aclose(self) -> None:
        """Close every constructed provider. Idempotent."""
        if self._closed:
            return
        self._closed = True
        for name, provider in self._providers.items():
            try:
                await provider.aclose()
            except Exception:
                logger.opt(exception=True).warning("Failed to close LLM provider '{}'", name)
        self._providers.clear()

    # -- observability -------------------------------------------------------

    async def _report_success(
        self, provider: LLMProvider, usage: Usage, started: float, *, streamed: bool
    ) -> None:
        latency_ms = int((perf_counter() - started) * 1000)
        logger.debug(
            "LLM request completed: provider={} model={} latency={}ms in={} out={} streamed={}",
            provider.name,
            provider.model,
            latency_ms,
            usage.input_tokens,
            usage.output_tokens,
            streamed,
        )
        # Suppressed: shutdown may close the bus while a request is in flight.
        with contextlib.suppress(EventBusError):
            await self._bus.publish(
                LLMRequestCompleted(
                    provider=provider.name,
                    model=provider.model,
                    latency_ms=latency_ms,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    streamed=streamed,
                )
            )

    async def _report_failure(self, provider: LLMProvider, exc: ProviderError) -> None:
        logger.warning(
            "LLM request failed: provider={} model={} retryable={}: {}",
            provider.name,
            provider.model,
            exc.retryable,
            exc,
        )
        with contextlib.suppress(EventBusError):
            await self._bus.publish(
                LLMRequestFailed(
                    provider=provider.name,
                    model=provider.model,
                    error=str(exc),
                    retryable=exc.retryable,
                )
            )
