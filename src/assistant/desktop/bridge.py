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


class _Pipeline(Protocol):
    async def run(self, utterance: str) -> str: ...


class UiBridge(QObject):
    """Turns bus events into Qt signals and drives the agent pipeline."""

    userMessage = Signal(str)
    responseReceived = Signal(str)
    routed = Signal(str, str)  # agent, reason
    voiceStateChanged = Signal(str)

    def __init__(self, bus: EventBus, pipeline: _Pipeline) -> None:
        super().__init__()
        self._bus = bus
        self._pipeline = pipeline
        self._subscriptions = [
            bus.subscribe(IntentClassified, self._on_intent, name="ui-bridge"),
            bus.subscribe(VoiceStateChanged, self._on_voice, name="ui-bridge"),
        ]

    def close(self) -> None:
        for subscription in self._subscriptions:
            self._bus.unsubscribe(subscription)
        self._subscriptions.clear()

    async def _on_intent(self, event: IntentClassified) -> None:
        self.routed.emit(event.agent, event.reason)

    async def _on_voice(self, event: VoiceStateChanged) -> None:
        self.voiceStateChanged.emit(event.state)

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
