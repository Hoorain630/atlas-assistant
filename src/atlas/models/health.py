"""Health reporting primitives shared by every Atlas service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class HealthState(StrEnum):
    """Coarse health classification for a service or the whole application."""

    OK = "ok"
    DEGRADED = "degraded"
    FAILING = "failing"


@dataclass(frozen=True, slots=True)
class HealthStatus:
    """Point-in-time health snapshot reported by a service."""

    state: HealthState
    detail: str = ""

    @classmethod
    def ok(cls, detail: str = "") -> HealthStatus:
        """Create an OK status."""
        return cls(HealthState.OK, detail)

    @classmethod
    def degraded(cls, detail: str) -> HealthStatus:
        """Create a DEGRADED status (working, but impaired)."""
        return cls(HealthState.DEGRADED, detail)

    @classmethod
    def failing(cls, detail: str) -> HealthStatus:
        """Create a FAILING status (not operational)."""
        return cls(HealthState.FAILING, detail)
