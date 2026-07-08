"""Voice agent I/O state tracking."""

from __future__ import annotations

import asyncio

from assistant.agents.events import TurnCompleted, UtteranceReceived, VoiceStateChanged
from assistant.agents.voice import VoiceAgent
from assistant.core.bus import EventBus


async def _settle() -> None:
    await asyncio.sleep(0.02)  # let the bus drain deliver the event


async def test_starts_idle(bus: EventBus) -> None:
    agent = VoiceAgent(bus)
    agent.start()
    assert agent.state == "idle"


async def test_explicit_state_events_are_tracked(bus: EventBus) -> None:
    agent = VoiceAgent(bus)
    agent.start()
    for state in ("listening", "speaking", "interrupted"):
        await bus.publish(VoiceStateChanged(state=state))
        await _settle()
        assert agent.state == state


async def test_invalid_state_is_ignored(bus: EventBus) -> None:
    agent = VoiceAgent(bus)
    agent.start()
    await bus.publish(VoiceStateChanged(state="listening"))
    await _settle()
    await bus.publish(VoiceStateChanged(state="bogus"))
    await _settle()
    assert agent.state == "listening"


async def test_turn_lifecycle_derives_processing_and_speaking(bus: EventBus) -> None:
    agent = VoiceAgent(bus)
    agent.start()
    await bus.publish(UtteranceReceived(turn_id="t", text="hi"))
    await _settle()
    assert agent.state == "processing"
    await bus.publish(TurnCompleted(turn_id="t", text="hello", agent="execution"))
    await _settle()
    assert agent.state == "speaking"
