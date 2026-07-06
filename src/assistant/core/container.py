"""Composition root: builds and owns the application's core services.

Deliberately *not* a DI framework. Services are constructed explicitly, in
dependency order, in :meth:`Container.create`; everything else receives its
dependencies as constructor arguments. Tests wire fakes by calling
``Container(settings=..., bus=...)`` directly.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from assistant.core.bus import EventBus
from assistant.core.config import AppSettings, load_settings
from assistant.core.logging import (
    configure_logging,
    install_asyncio_exception_handler,
    install_crash_handlers,
)


class Container:
    """Holds the wired core services: settings, logging, and the event bus."""

    def __init__(self, *, settings: AppSettings, bus: EventBus) -> None:
        self.settings = settings
        self.bus = bus
        self._closed = False

    @classmethod
    async def create(
        cls,
        *,
        profile: str | None = None,
        debug: bool | None = None,
    ) -> Container:
        """Build the container inside a running event loop.

        Order matters: settings first (everything needs them), then logging
        (so every later step is observable), then crash handlers, then the
        event bus.

        Args:
            profile: Named profile from ``config/config.yaml``; ``None`` uses
                the environment / file default.
            debug: Force debug mode on/off; ``None`` defers to configuration.

        Raises:
            ConfigurationError: If configuration cannot be loaded or is invalid.
        """
        if debug is None:
            settings = load_settings(profile=profile)
        else:
            settings = load_settings(profile=profile, debug=debug)

        configure_logging(settings)
        install_crash_handlers()
        install_asyncio_exception_handler(asyncio.get_running_loop())

        settings.data_dir.mkdir(parents=True, exist_ok=True)

        bus = EventBus()
        logger.debug(
            "Container created (profile={}, debug={})", settings.profile, settings.debug
        )
        return cls(settings=settings, bus=bus)

    async def aclose(self) -> None:
        """Shut down owned services in reverse construction order. Idempotent."""
        if self._closed:
            return
        self._closed = True
        await self.bus.aclose()
        logger.debug("Container closed")
