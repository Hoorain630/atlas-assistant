"""Barge-in speech gate (debounced speech decision)."""

from __future__ import annotations

from assistant.voice.barge_in import SpeechGate


def test_trips_after_required_consecutive_frames() -> None:
    gate = SpeechGate(required_frames=3)
    assert gate.feed(True) is False
    assert gate.feed(True) is False
    assert gate.feed(True) is True  # third consecutive -> trip


def test_silence_resets_the_run() -> None:
    gate = SpeechGate(required_frames=2)
    assert gate.feed(True) is False
    assert gate.feed(False) is False  # reset
    assert gate.feed(True) is False
    assert gate.feed(True) is True


def test_reset_clears_state() -> None:
    gate = SpeechGate(required_frames=2)
    gate.feed(True)
    gate.reset()
    assert gate.feed(True) is False  # run restarted from zero
