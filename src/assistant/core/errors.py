"""Application exception hierarchy.

Every error Atlas raises deliberately derives from :class:`AssistantError`,
so callers can distinguish "our" failures from bugs and third-party errors.
"""

from __future__ import annotations


class AssistantError(Exception):
    """Base class for all application-defined errors."""


class ConfigurationError(AssistantError):
    """Configuration is missing, malformed, or inconsistent.

    Raised during startup; the entry point turns it into a readable
    message on stderr and a non-zero exit code instead of a traceback.
    """


class EventBusError(AssistantError):
    """Invalid event-bus operation (e.g. publishing on a closed bus)."""


class DatabaseError(AssistantError):
    """A persistence operation failed (connection, migration, or query)."""
