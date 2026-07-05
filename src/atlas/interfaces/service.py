"""Lifecycle contract implemented by every long-running Atlas component."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from atlas.models.health import HealthStatus


@runtime_checkable
class Service(Protocol):
    """A startable, stoppable, health-reporting component.

    The application lifecycle (``atlas.core.application``) starts services in
    dependency order, stops them in reverse order, and polls ``health()``.
    Implementations must make ``start``/``stop`` idempotent and time-bounded.
    """

    @property
    def name(self) -> str:
        """Stable, human-readable service identifier (e.g. ``events.bus``)."""
        ...

    async def start(self) -> None:
        """Bring the service to an operational state."""
        ...

    async def stop(self) -> None:
        """Release resources and stop gracefully; must never raise."""
        ...

    def health(self) -> HealthStatus:
        """Report current health without side effects."""
        ...
