"""User-facing text for failed specialist turns (spoken aloud in voice mode)."""

from __future__ import annotations

import asyncio
from typing import Any

from assistant.agents.base import SpecialistAgent, _friendly_provider_failure, new_id
from assistant.agents.events import TaskCompleted, TaskDispatched
from assistant.core.bus import EventBus
from assistant.llm.errors import ProviderError


def test_friendly_text_by_failure_kind() -> None:
    rate = ProviderError("HTTP 429 {'huge': 'json blob'}", provider="groq",
                         retryable=True, status_code=429)
    assert "request limit" in _friendly_provider_failure(rate)
    assert "json blob" not in _friendly_provider_failure(rate)  # never the raw payload

    flaky = ProviderError("timeout", provider="groq", retryable=True)
    assert "try that again" in _friendly_provider_failure(flaky)

    hard = ProviderError("bad key", provider="groq", retryable=False)
    assert "provider settings" in _friendly_provider_failure(hard)


class RateLimited(SpecialistAgent):
    name = "execution"

    async def handle(self, instruction: str, context: dict[str, Any], turn_id: str) -> str:
        raise ProviderError(
            "groq request failed (HTTP 429): {'error': {'message': 'Rate limit ...'}}",
            provider="groq", retryable=True, status_code=429,
        )


async def test_rate_limited_turn_is_speakable(bus: EventBus) -> None:
    agent = RateLimited(bus)
    agent.start()
    got: list[TaskCompleted] = []
    done = asyncio.Event()

    async def on_completed(event: TaskCompleted) -> None:
        got.append(event)
        done.set()

    subscription = bus.subscribe(TaskCompleted, on_completed, name="test")
    try:
        await bus.publish(TaskDispatched(
            turn_id=new_id(), task_id=new_id(), agent="execution", instruction="hi"
        ))
        await asyncio.wait_for(done.wait(), timeout=3.0)
        completed = got[0]
    finally:
        bus.unsubscribe(subscription)
        agent.stop()

    assert completed.ok is False
    assert "request limit" in completed.output       # short + human
    assert "429" not in completed.output             # no raw blob to speak
    assert len(completed.output) < 160