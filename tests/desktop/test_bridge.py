"""UiBridge: bus events -> Qt signals, and driving the pipeline."""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("PySide6")

from assistant.agents.events import IntentClassified, VoiceStateChanged  # noqa: E402
from assistant.core.bus import EventBus  # noqa: E402
from assistant.desktop.bridge import UiBridge  # noqa: E402


class FakePipeline:
    def __init__(self, reply: str = "answer", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[str] = []

    async def run(self, utterance: str) -> str:
        self.calls.append(utterance)
        if self.error is not None:
            raise self.error
        return self.reply


async def test_run_drives_pipeline_and_emits_response(qapp) -> None:
    bus = EventBus()
    pipeline = FakePipeline("the capital is Paris")
    bridge = UiBridge(bus, pipeline)
    responses: list[str] = []
    states: list[str] = []
    bridge.responseReceived.connect(responses.append)
    bridge.voiceStateChanged.connect(states.append)

    await bridge._run("what's the capital of France")
    await asyncio.sleep(0.05)  # let the bus deliver the state events

    assert pipeline.calls == ["what's the capital of France"]
    assert responses == ["the capital is Paris"]
    assert "processing" in states  # visualizer animates while thinking
    assert "idle" in states  # ...and settles afterward
    bridge.close()
    await bus.aclose()


async def test_intent_event_becomes_routed_signal(qapp) -> None:
    bus = EventBus()
    bridge = UiBridge(bus, FakePipeline())
    routed: list[tuple[str, str]] = []
    bridge.routed.connect(lambda agent, reason: routed.append((agent, reason)))

    await bus.publish(IntentClassified(turn_id="t", text="hi", agent="execution", reason="do it"))
    await asyncio.sleep(0.05)

    assert routed == [("execution", "do it")]
    bridge.close()
    await bus.aclose()


async def test_voice_state_event_becomes_signal(qapp) -> None:
    bus = EventBus()
    bridge = UiBridge(bus, FakePipeline())
    states: list[str] = []
    bridge.voiceStateChanged.connect(states.append)

    await bus.publish(VoiceStateChanged(state="listening"))
    await asyncio.sleep(0.05)

    assert states == ["listening"]
    bridge.close()
    await bus.aclose()


async def test_pipeline_error_is_reported(qapp) -> None:
    bus = EventBus()
    bridge = UiBridge(bus, FakePipeline(error=RuntimeError("boom")))
    responses: list[str] = []
    bridge.responseReceived.connect(responses.append)

    await bridge._run("do something")
    await asyncio.sleep(0.05)

    assert responses and "boom" in responses[0]
    bridge.close()
    await bus.aclose()
