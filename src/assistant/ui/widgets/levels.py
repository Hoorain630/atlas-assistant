"""Voice-visualizer bar heights as a pure function of I/O state (no Qt).

The visualizer widget calls :func:`bar_levels` every animation frame with an
advancing ``phase``; the assistant's live state (idle/listening/processing/
speaking/interrupted) shapes the motion. Deterministic, so it's unit-tested
without a display.
"""

from __future__ import annotations

import math

VISUAL_STATES = ("idle", "listening", "processing", "speaking", "interrupted")


def _clamp(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def bar_levels(state: str, phase: float, count: int = 24) -> list[float]:
    """Return *count* bar heights in [0, 1] for *state* at animation *phase*."""
    if count <= 0:
        return []
    mid = (count - 1) / 2 if count > 1 else 0.0
    levels: list[float] = []
    for i in range(count):
        # Center-weighted envelope so bars taper toward the edges.
        center = 1.0 - (abs(i - mid) / mid if mid else 0.0)
        if state == "listening":
            value = 0.15 + 0.35 * center + 0.15 * math.sin(phase * 2 + i * 0.5)
        elif state == "speaking":
            value = (
                0.25
                + 0.55 * center
                + 0.22 * math.sin(phase * 3 + i * 0.7)
                + 0.10 * math.sin(phase * 5 + i)
            )
        elif state == "processing":
            # A traveling wave reads as "thinking".
            value = 0.20 + 0.18 * center + 0.20 * math.sin(phase * 4 - i * 0.6)
        elif state == "interrupted":
            value = 0.05
        else:  # idle - a gentle breathing baseline
            value = 0.08 + 0.05 * center + 0.03 * math.sin(phase + i * 0.3)
        levels.append(_clamp(value))
    return levels
