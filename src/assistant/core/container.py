"""Composition root: builds and owns the application's core services.

Deliberately *not* a DI framework. Services are constructed explicitly, in
dependency order, in :meth:`Container.create`; everything else receives its
dependencies as constructor arguments. Tests wire fakes by calling
``Container(settings=..., bus=..., llm=...)`` directly.

This module is the one sanctioned exception to "core imports nothing from
``assistant.*``" - a composition root wires every layer by definition.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from assistant.automation.executor import shutdown_system_executor
from assistant.core.bus import EventBus
from assistant.core.config import AppSettings, load_settings
from assistant.core.logging import (
    configure_logging,
    install_asyncio_exception_handler,
    install_crash_handlers,
)
from assistant.database.engine import Database
from assistant.database.repositories import (
    MessageRepository,
    ProfileRepository,
    SessionRepository,
)
from assistant.llm.router import ModelRouter
from assistant.memory.embeddings import LocalOnnxEmbeddings
from assistant.memory.long_term import LongTermMemory
from assistant.plugins.api import PluginServices
from assistant.plugins.loader import load_builtin_plugins
from assistant.plugins.registry import PluginRegistry
from assistant.productivity.scheduler import shutdown_scheduler
from assistant.security.audit import AuditLog
from assistant.security.policy import PermissionPolicy
from assistant.security.secrets import (
    SecretStore,
    configure_default_store,
    create_secret_store,
)


class Container:
    """Holds the wired core services: settings, logging, bus, LLM router, storage."""

    def __init__(
        self,
        *,
        settings: AppSettings,
        bus: EventBus,
        llm: ModelRouter,
        db: Database,
        sessions: SessionRepository,
        messages: MessageRepository,
        profile: ProfileRepository,
        long_term: LongTermMemory | None,
        plugins: PluginRegistry,
        audit: AuditLog,
        secrets: SecretStore,
    ) -> None:
        self.settings = settings
        self.bus = bus
        self.llm = llm
        self.db = db
        self.sessions = sessions
        self.messages = messages
        self.profile = profile
        self.long_term = long_term
        self.plugins = plugins
        self.audit = audit
        self.secrets = secrets
        self._closed = False

    @classmethod
    async def create(
        cls,
        *,
        profile: str | None = None,
        debug: bool | None = None,
        quiet_console: bool = False,
    ) -> Container:
        """Build the container inside a running event loop.

        Order matters: settings first (everything needs them), then logging
        (so every later step is observable), then crash handlers, then the
        event bus.

        Args:
            profile: Named profile from ``config/config.yaml``; ``None`` uses
                the environment / file default.
            debug: Force debug mode on/off; ``None`` defers to configuration.
            quiet_console: Keep the console sink at WARNING (unless debug is
                on) for surfaces that own the terminal, like the chat REPL.
                The file sink still captures everything.

        Raises:
            ConfigurationError: If configuration cannot be loaded or is invalid.
        """
        if debug is None:
            settings = load_settings(profile=profile)
        else:
            settings = load_settings(profile=profile, debug=debug)

        console_level = "WARNING" if quiet_console and not settings.debug else None
        configure_logging(settings, console_level=console_level)
        install_crash_handlers()
        install_asyncio_exception_handler(asyncio.get_running_loop())

        settings.data_dir.mkdir(parents=True, exist_ok=True)

        bus = EventBus()
        llm = ModelRouter(settings=settings.llm, bus=bus)

        db = Database(settings.data_dir / "assistant.db")
        await db.open()

        # Constructed eagerly but opens lazily: chromadb and the embedding
        # model are only loaded when memory is actually used.
        long_term: LongTermMemory | None = None
        if settings.memory.long_term.enabled:
            long_term = LongTermMemory(
                path=settings.data_dir / "chroma",
                embeddings=LocalOnnxEmbeddings(),
                settings=settings.memory.long_term,
            )

        secrets = create_secret_store(
            backend=settings.security.secrets_backend,
            directory=settings.data_dir / "secrets",
        )
        configure_default_store(secrets)  # provider API keys resolve through it

        audit = AuditLog(
            settings.data_dir / "audit.jsonl",
            enabled=settings.security.audit_enabled,
            actor_profile=settings.profile,
        )
        policy = PermissionPolicy(
            allow=settings.security.permissions.allow,
            block=settings.security.permissions.block,
        )

        plugins = PluginRegistry(
            bus=bus,
            timeout_seconds=settings.plugins.execute_timeout_seconds,
            policy=policy,
            audit=audit,
            confirm_timeout_seconds=settings.security.confirm_timeout_seconds,
        )
        if settings.plugins.enabled:
            services = PluginServices(settings=settings, db=db, bus=bus, llm=llm)
            for plugin in load_builtin_plugins(services):
                if plugin.metadata.name in settings.plugins.disabled:
                    logger.info("Plugin '{}' disabled by configuration", plugin.metadata.name)
                    continue
                try:
                    plugins.register(plugin)
                except ValueError:
                    logger.opt(exception=True).warning(
                        "Skipping invalid plugin '{}'", plugin.metadata.name
                    )

        logger.debug(
            "Container created (profile={}, debug={})", settings.profile, settings.debug
        )
        return cls(
            settings=settings,
            bus=bus,
            llm=llm,
            db=db,
            sessions=SessionRepository(db),
            messages=MessageRepository(db),
            profile=ProfileRepository(db),
            long_term=long_term,
            plugins=plugins,
            audit=audit,
            secrets=secrets,
        )

    async def aclose(self) -> None:
        """Shut down owned services in reverse construction order. Idempotent."""
        if self._closed:
            return
        self._closed = True
        await self.plugins.aclose()  # stops any in-progress screen recording
        await shutdown_scheduler()  # stops the reminders/alarms scheduler
        shutdown_system_executor()  # stops the dedicated STA automation thread
        await self.llm.aclose()
        if self.long_term is not None:
            await self.long_term.aclose()
        await self.db.close()
        await self.bus.aclose()
        logger.debug("Container closed")
