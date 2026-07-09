"""Events the plugin layer publishes on the core event bus."""

from __future__ import annotations

from dataclasses import dataclass

from assistant.core.events import Event
from assistant.plugins.api import Risk


@dataclass(frozen=True, kw_only=True)
class PluginExecutionStarted(Event):
    """A tool call was routed to a plugin."""

    plugin: str
    call_id: str
    risk: Risk
    arguments_preview: str


@dataclass(frozen=True, kw_only=True)
class PluginExecutionCompleted(Event):
    """A plugin finished successfully."""

    plugin: str
    call_id: str
    duration_ms: int
    result_preview: str


@dataclass(frozen=True, kw_only=True)
class PluginExecutionFailed(Event):
    """A plugin raised, timed out, or the tool name was unknown."""

    plugin: str
    call_id: str
    error: str
    timed_out: bool


@dataclass(frozen=True, kw_only=True)
class PluginExecutionBlocked(Event):
    """The safety layer refused a call (policy or missing confirmation)."""

    plugin: str
    call_id: str
    reason: str


@dataclass(frozen=True, kw_only=True)
class TimerFired(Event):
    """A countdown set via the timer plugin has elapsed."""

    label: str
    seconds: float


@dataclass(frozen=True, kw_only=True)
class ScheduledFired(Event):
    """A reminder or alarm reached its due time."""

    kind: str  # "reminder" | "alarm"
    label: str


@dataclass(frozen=True, kw_only=True)
class PomodoroPhaseChanged(Event):
    """A Pomodoro session entered a new phase."""

    phase: str  # "work" | "break" | "done"
    cycle: int
    total_cycles: int
    minutes: float
