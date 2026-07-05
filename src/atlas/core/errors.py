"""Central exception hierarchy and global error-handling helpers.

Every Atlas-raised exception derives from :class:`AtlasError` and carries a
``user_message`` suitable for showing (or later, speaking) to the user,
separate from the technical message that goes to the logs.
"""

from __future__ import annotations

import logging
import sys
from types import TracebackType


class AtlasError(Exception):
    """Base class for all errors raised by Atlas code."""

    user_message: str = "Something went wrong inside Atlas."

    def __init__(self, message: str, *, user_message: str | None = None) -> None:
        """Store the technical message and an optional user-facing override."""
        super().__init__(message)
        if user_message is not None:
            self.user_message = user_message


class ConfigurationError(AtlasError):
    """Configuration is missing, malformed, or fails validation."""

    user_message = "Atlas configuration is invalid — check the config files."


class ServiceError(AtlasError):
    """Dependency-injection or service-resolution failure."""

    user_message = "An internal Atlas service is misconfigured."


class LifecycleError(AtlasError):
    """Startup or shutdown sequencing failure."""

    user_message = "Atlas could not start correctly."


class EventBusError(AtlasError):
    """Event bus misuse or dispatch infrastructure failure."""

    user_message = "Atlas internal messaging failed."


class PluginError(AtlasError):
    """Plugin discovery, validation, or lifecycle failure."""

    user_message = "A plugin could not be processed."


class DatabaseError(AtlasError):
    """Local database access failure."""

    user_message = "Atlas local storage is unavailable."


class ExecutionError(AtlasError):
    """Runtime/execution-core failure.

    Invalid instruction, capability conflict, or pipeline misuse.
    """

    user_message = "Atlas could not carry out that action."


def install_global_exception_handlers(logger: logging.Logger) -> None:
    """Route otherwise-unhandled exceptions into the Atlas log.

    Installs a ``sys.excepthook`` for synchronous code. The asyncio loop
    exception handler is installed separately by the application lifecycle,
    which has access to the running loop.
    """

    def _hook(
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook


def user_message_for(exc: BaseException) -> str:
    """Return a friendly, non-technical message for any exception."""
    if isinstance(exc, AtlasError):
        return exc.user_message
    return AtlasError.user_message
