"""Region-picker coordinate math (the interactive overlay is not unit-tested)."""

from __future__ import annotations

from assistant.vision.region import normalize_region


def test_normalizes_forward_drag() -> None:
    assert normalize_region(10, 20, 110, 220) == (10, 20, 100, 200)


def test_normalizes_reverse_drag() -> None:
    # Dragging up-left must still yield a positive-size top-left region.
    assert normalize_region(110, 220, 10, 20) == (10, 20, 100, 200)


def test_rejects_tiny_selection() -> None:
    assert normalize_region(50, 50, 51, 51) is None
    assert normalize_region(50, 50, 50, 50) is None
