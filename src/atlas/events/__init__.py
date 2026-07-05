"""Event-driven communication fabric — modules talk only through the bus."""

from atlas.events.bus import EventBus, Handler
from atlas.events.envelope import Event, EventPriority

__all__ = ["Event", "EventBus", "EventPriority", "Handler"]
