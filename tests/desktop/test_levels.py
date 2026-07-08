"""Pure voice-visualizer level model (no Qt)."""

from __future__ import annotations

from assistant.ui.widgets.levels import bar_levels


def test_returns_requested_count_in_range() -> None:
    levels = bar_levels("speaking", phase=1.0, count=20)
    assert len(levels) == 20
    assert all(0.0 <= v <= 1.0 for v in levels)


def test_zero_count() -> None:
    assert bar_levels("idle", 0.0, 0) == []


def test_deterministic() -> None:
    assert bar_levels("listening", 2.5, 16) == bar_levels("listening", 2.5, 16)


def test_interrupted_is_flat_low() -> None:
    levels = bar_levels("interrupted", 3.0, 12)
    assert all(v < 0.1 for v in levels)


def test_speaking_is_livelier_than_idle() -> None:
    # Average energy over a sweep of phases: speaking should exceed idle.
    def energy(state: str) -> float:
        total = 0.0
        for step in range(20):
            total += sum(bar_levels(state, step * 0.3, 16))
        return total

    assert energy("speaking") > energy("idle")


def test_unknown_state_falls_back_to_idle_shape() -> None:
    assert bar_levels("bogus", 1.0, 10) == bar_levels("idle", 1.0, 10)
