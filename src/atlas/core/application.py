"""Application lifecycle: ordered startup, graceful shutdown, startup checks.

Startup order (dependencies first):
    configuration (already loaded) -> logging -> DI container -> event bus
    -> database -> plugin manager -> startup checks -> banner

Shutdown runs the exact reverse order and is error-tolerant: a failure to
stop one service never prevents the remaining services from stopping.
"""

from __future__ import annotations

import asyncio
from typing import Any

from atlas import __version__
from atlas.config.settings import AtlasSettings
from atlas.core.banner import render_banner
from atlas.core.container import ServiceContainer
from atlas.core.errors import LifecycleError, install_global_exception_handlers
from atlas.core.health import HealthService
from atlas.core.logging import configure_logging, get_logger
from atlas.database.engine import SCHEMA_VERSION, Database
from atlas.events.bus import EventBus
from atlas.events.envelope import Event
from atlas.interfaces.service import Service
from atlas.models.health import HealthState
from atlas.plugins.manager import PluginManager
from atlas.runtime.background import BackgroundTaskManager
from atlas.runtime.manager import AtlasRuntime


class AtlasApplication:
    """Owns the lifecycle of the Atlas core runtime."""

    def __init__(self, settings: AtlasSettings) -> None:
        """Prepare an application around validated settings (nothing starts yet)."""
        self._settings = settings
        self._container = ServiceContainer()
        self._services: list[Service] = []
        self._shutdown_requested = asyncio.Event()
        self._started = False
        self._logger = get_logger("core.application")

    @property
    def container(self) -> ServiceContainer:
        """The application's dependency-injection container."""
        return self._container

    @property
    def settings(self) -> AtlasSettings:
        """The validated settings this application runs with."""
        return self._settings

    @property
    def is_running(self) -> bool:
        """True between a successful ``start()`` and ``stop()``."""
        return self._started

    async def start(self) -> None:
        """Run the full startup sequence.

        Raises:
            LifecycleError: If already started or a startup check fails.
        """
        if self._started:
            raise LifecycleError("Atlas is already running")

        configure_logging(self._settings.logging)
        install_global_exception_handlers(self._logger)
        asyncio.get_running_loop().set_exception_handler(self._asyncio_exception_handler)
        self._logger.info("Starting Atlas v%s (%s)", __version__, self._settings.app.environment)

        self._register_services()
        started: list[Service] = []
        try:
            for service in self._services:
                self._logger.debug("Starting service: %s", service.name)
                await service.start()
                started.append(service)
            await self._startup_checks()
        except Exception:
            # Fail-safe: never leave half-started services behind.
            for service in reversed(started):
                await self._stop_quietly(service)
            raise

        self._started = True
        bus = self._container.resolve(EventBus)
        await bus.publish(
            Event(
                topic="system.startup",
                source="core.application",
                payload={"version": __version__, "environment": self._settings.app.environment},
            )
        )
        health = self._container.resolve(HealthService)
        plugin_count = len(self._container.resolve(PluginManager).records)
        print(
            render_banner(self._settings, __version__, plugin_count, health.overall()),
            flush=True,
        )
        self._logger.info("Atlas core infrastructure initialized - ready for future modules.")

    async def stop(self) -> None:
        """Run the shutdown sequence (idempotent, error-tolerant)."""
        if not self._started:
            return
        self._started = False
        bus = self._container.resolve(EventBus)
        try:
            await bus.publish(Event(topic="system.shutdown", source="core.application"))
        except Exception:
            self._logger.exception("Failed to publish shutdown event")
        for service in reversed(self._services):
            await self._stop_quietly(service)
        self._logger.info("Atlas shut down cleanly.")

    def request_shutdown(self) -> None:
        """Signal :meth:`wait_for_shutdown` to return.

        Thread-safe when invoked via ``loop.call_soon_threadsafe`` (as the
        signal handler in ``__main__`` does).
        """
        self._shutdown_requested.set()

    async def wait_for_shutdown(self) -> None:
        """Block until a shutdown is requested (signal handler, UI, or test)."""
        await self._shutdown_requested.wait()

    def _register_services(self) -> None:
        """Compose the object graph — the single composition root of the kernel process."""
        container = self._container
        container.register_instance(AtlasSettings, self._settings)
        container.register_factory(
            EventBus, lambda c: EventBus(error_topic=self._settings.events.error_topic)
        )
        container.register_factory(Database, lambda c: Database(self._settings.database))
        container.register_factory(
            AtlasRuntime, lambda c: AtlasRuntime(self._settings, c.resolve(EventBus))
        )
        container.register_factory(
            BackgroundTaskManager, lambda c: BackgroundTaskManager(c.resolve(EventBus))
        )
        container.register_factory(
            PluginManager,
            lambda c: PluginManager(self._settings.plugins, c.resolve(EventBus)),
        )
        container.register_factory(HealthService, lambda c: HealthService())
        # TODO(Phase 2+): voice pipeline, AI providers, memory, and Windows
        # integration services register here, each behind its interface;
        # plugins bind their capabilities to the runtime's gateway.

        health = container.resolve(HealthService)
        ordered: list[Service] = [
            container.resolve(EventBus),
            container.resolve(Database),
            container.resolve(AtlasRuntime),
            container.resolve(BackgroundTaskManager),
            container.resolve(PluginManager),
        ]
        for service in ordered:
            health.track(service)
        self._services = ordered

    async def _startup_checks(self) -> None:
        """Verify the core came up correctly before declaring readiness."""
        database = self._container.resolve(Database)
        version = await asyncio.to_thread(database.schema_version)
        if version != SCHEMA_VERSION:
            raise LifecycleError(
                f"Database schema v{version} does not match expected v{SCHEMA_VERSION}"
            )
        health = self._container.resolve(HealthService)
        overall = health.overall()
        if overall.state is HealthState.FAILING:
            raise LifecycleError(f"Startup health check failed: {overall.detail}")
        self._logger.debug("Startup checks passed: %s", overall.detail)

    async def _stop_quietly(self, service: Service) -> None:
        try:
            self._logger.debug("Stopping service: %s", service.name)
            await service.stop()
        except Exception:
            self._logger.exception("Service %s failed to stop cleanly", service.name)

    def _asyncio_exception_handler(
        self, loop: asyncio.AbstractEventLoop, context: dict[str, Any]
    ) -> None:
        exception = context.get("exception")
        if exception is not None:
            self._logger.critical("Unhandled asyncio exception", exc_info=exception)
        else:
            self._logger.critical("Unhandled asyncio error: %s", context.get("message"))
