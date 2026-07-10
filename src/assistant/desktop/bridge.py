"""Bridge between the async agent/voice pipelines and Qt widgets.

Bus handlers run on the qasync loop (the Qt thread), so they safely re-emit
bus events as Qt signals the widgets connect to. ``send`` schedules a turn on
the agent pipeline and reports the response - and publishes voice-state
transitions so the visualizer animates while the assistant thinks.
"""

from __future__ import annotations

import asyncio
from typing import Protocol

from loguru import logger
from PySide6.QtCore import QObject, Signal

from assistant.agents.events import IntentClassified, VoiceStateChanged
from assistant.core.bus import EventBus
from assistant.plugins.events import PomodoroPhaseChanged, ScheduledFired, TimerFired


class _Pipeline(Protocol):
    async def run(self, utterance: str) -> str: ...


class UiBridge(QObject):
    """Turns bus events into Qt signals and drives the agent pipeline."""

    userMessage = Signal(str)
    responseReceived = Signal(str)
    routed = Signal(str, str)  # agent, reason
    voiceStateChanged = Signal(str)
    notification = Signal(str, str)  # title, body - real reminders/alarms/timers
    pomodoroPhase = Signal(str)      # status text for the Focus page
    ttsLevel = Signal(float)         # live TTS playback level (0..1) for the orb ring

    def __init__(self, bus: EventBus, pipeline: _Pipeline) -> None:
        super().__init__()
        self._bus = bus
        self._pipeline = pipeline
        self._subscriptions = [
            bus.subscribe(IntentClassified, self._on_intent, name="ui-bridge"),
            bus.subscribe(VoiceStateChanged, self._on_voice, name="ui-bridge"),
            bus.subscribe(ScheduledFired, self._on_scheduled, name="ui-bridge"),
            bus.subscribe(TimerFired, self._on_timer, name="ui-bridge"),
            bus.subscribe(PomodoroPhaseChanged, self._on_pomodoro, name="ui-bridge"),
        ]

    def close(self) -> None:
        for subscription in self._subscriptions:
            self._bus.unsubscribe(subscription)
        self._subscriptions.clear()

    async def _on_intent(self, event: IntentClassified) -> None:
        self.routed.emit(event.agent, event.reason)

    async def _on_voice(self, event: VoiceStateChanged) -> None:
        self.voiceStateChanged.emit(event.state)

    async def _on_scheduled(self, event: ScheduledFired) -> None:
        self.notification.emit(event.kind.capitalize(), event.label)

    async def _on_timer(self, event: TimerFired) -> None:
        self.notification.emit("Timer", f"'{event.label}' finished")

    async def _on_pomodoro(self, event: PomodoroPhaseChanged) -> None:
        if event.phase == "done":
            status = "Session complete — nice work!"
        else:
            phase = {"work": "Focus time", "break": "Break"}.get(event.phase, event.phase)
            status = f"{phase} · cycle {event.cycle}/{event.total_cycles}"
        self.pomodoroPhase.emit(status)
        self.notification.emit("Pomodoro", status)

    def send(self, text: str) -> None:
        """Fire off a turn (called from the UI thread)."""
        self.userMessage.emit(text)
        asyncio.ensure_future(self._run(text))

    async def _run(self, text: str) -> None:
        await self._bus.publish(VoiceStateChanged(state="processing"))
        try:
            response = await self._pipeline.run(text)
            self.responseReceived.emit(response)
        except Exception as exc:
            logger.opt(exception=True).error("Agent turn failed in the desktop UI")
            self.responseReceived.emit(f"[error] {exc}")
        finally:
            await self._bus.publish(VoiceStateChanged(state="idle"))
