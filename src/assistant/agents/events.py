"""The agent-layer event vocabulary.

Agents never import or call each other - they communicate only by publishing
and subscribing to these events on the Phase-1 event bus. One user turn flows:

    UtteranceReceived -> (coordinator classifies) -> IntentClassified
                      -> TaskDispatched(agent=X) -> (specialist runs)
                      -> TaskCompleted -> TurnCompleted

The Reasoning agent fans out further TaskDispatched/TaskCompleted pairs of its
own. ``turn_id`` correlates everything in a turn; ``task_id`` correlates one
dispatch with its completion.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from assistant.core.events import Event


@dataclass(frozen=True, kw_only=True)
class UtteranceReceived(Event):
    """A user utterance enters the pipeline."""

    turn_id: str
    text: str


@dataclass(frozen=True, kw_only=True)
class IntentClassified(Event):
    """The coordinator's routing decision (observability)."""

    turn_id: str
    text: str
    agent: str
    reason: str = ""


@dataclass(frozen=True, kw_only=True)
class TaskDispatched(Event):
    """A request for one named specialist to handle an instruction."""

    turn_id: str
    task_id: str
    agent: str
    instruction: str
    context: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class TaskCompleted(Event):
    """A specialist's result for a dispatched task."""

    turn_id: str
    task_id: str
    agent: str
    output: str
    ok: bool = True


@dataclass(frozen=True, kw_only=True)
class TurnCompleted(Event):
    """The final user-facing response for a turn."""

    turn_id: str
    text: str
    agent: str


@dataclass(frozen=True, kw_only=True)
class VoiceStateChanged(Event):
    """I/O state transitions the Voice agent tracks."""

    state: str  # idle | listening | processing | speaking | interrupted
    turn_id: str | None = None
