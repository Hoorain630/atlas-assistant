"""Voice agent: a thin I/O state tracker.

It doesn't do any audio itself - the voice pipeline publishes
:class:`VoiceStateChanged`, and this agent derives coarse state from turn
lifecycle events too, exposing a single ``state`` other components can read
(idle / listening / processing / speaking / interrupted).
"""

from __future__ import annotations

from assistant.agents.base import Agent
from assistant.agents.events import TurnCompleted, UtteranceReceived, VoiceStateChanged
from assistant.core.bus import EventBus

_VALID_STATES = frozenset({"idle", "listening", "processing", "speaking", "interrupted"})


class VoiceAgent(Agent):
    name = "voice"

    def __init__(self, bus: EventBus) -> None:
        super().__init__(bus)
        self._state = "idle"

    @property
    def state(self) -> str:
        return self._state

    def _subscribe(self) -> None:
        self._on(VoiceStateChanged, self._on_state)
        self._on(UtteranceReceived, self._on_utterance)
        self._on(TurnCompleted, self._on_turn)

    async def _on_state(self, event: VoiceStateChanged) -> None:
        if event.state in _VALID_STATES:
            self._state = event.state

    async def _on_utterance(self, event: UtteranceReceived) -> None:
        self._state = "processing"

    async def _on_turn(self, event: TurnCompleted) -> None:
        # A reply is ready to be spoken; the pipeline flips back to listening/
        # idle (or interrupted) via VoiceStateChanged.
        self._state = "speaking"
