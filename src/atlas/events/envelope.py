"""Event envelope and priority definitions for the Atlas event bus."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import IntEnum
from typing import Any
from uuid import uuid4


class EventPriority(IntEnum):
    """Dispatch priority carried by every event.

    The foundation bus dispatches immediately; the priority field exists now
    so prioritized queue lanes (SDS §9.4) can be added later without changing
    the envelope contract.
    """

    LOW = 0
    NORMAL = 10
    HIGH = 20
    CRITICAL = 30


def _new_id() -> str:
    return uuid4().hex


@dataclass(frozen=True, slots=True)
class Event:
    """Immutable message published on the event bus.

    Attributes:
        topic: Namespaced, past-tense topic (e.g. ``plugin.loaded``).
        payload: Arbitrary JSON-serializable data.
        source: Identity of the publishing module.
        priority: Dispatch priority (see :class:`EventPriority`).
        correlation_id: Groups all messages of one interaction/task tree.
        event_id: Unique identifier of this event instance.
        timestamp: UTC creation time.
    """

    topic: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    source: str = "atlas"
    priority: EventPriority = EventPriority.NORMAL
    correlation_id: str = field(default_factory=_new_id)
    event_id: str = field(default_factory=_new_id)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
