"""Event types published on the core event bus.

Every event is an immutable dataclass deriving from :class:`Event`.
Modules own the events they publish; application-lifecycle events live here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid4().hex


@dataclass(frozen=True, kw_only=True)
class Event:
    """Base class for all bus events.

    Subclass, add payload fields, and publish instances via
    :meth:`assistant.core.bus.EventBus.publish`. Instances are frozen so a
    subscriber can never mutate what another subscriber sees.
    """

    event_id: str = field(default_factory=_new_id)
    occurred_at: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True, kw_only=True)
class AppStarted(Event):
    """Published once startup completed and the assistant is ready."""

    profile: str
    version: str
    debug: bool


@dataclass(frozen=True, kw_only=True)
class AppStopping(Event):
    """Published when an orderly shutdown begins."""

    reason: str
