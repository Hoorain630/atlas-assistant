"""Procedural glow pulsation per state (pure, unit-tested).

Drives the radial-gradient fallback shown until real ``assets/orb/*.mp4``
clips are dropped in. Every state's motion is a sum of sines - inherently
seamless (no loop seam) - returning a 0..1 "pulse" the painter maps to the
glow's radius and opacity. The speaking pulse is driven by live amplitude.
"""

from __future__ import annotations

import math


def _clamp(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def glow_pulse(state: str, phase: float, amplitude: float = 0.0) -> float:
    """A 0..1 pulsation for *state* at animation *phase* (speaking uses amplitude)."""
    if state == "speaking":
        return _clamp(0.42 + 0.58 * _clamp(amplitude) + 0.04 * math.sin(phase * 6.0))
    if state == "listening":
        return _clamp(0.55 + 0.20 * math.sin(phase * 1.9))
    if state == "thinking":
        return _clamp(0.50 + 0.14 * math.sin(phase * 3.1) + 0.08 * math.sin(phase * 1.27))
    # idle - a slow, calm breathing baseline.
    return _clamp(0.50 + 0.09 * math.sin(phase * 0.85))


def ring_radii(level: float, count: int, phase: float) -> list[float]:
    """Per-segment ring extension (0..1) for the speaking visualizer ring.

    A center-weighted band modulated by live *level* plus a traveling ripple,
    so the ring breathes with the audio. Deterministic -> unit-tested.
    """
    if count <= 0:
        return []
    level = _clamp(level)
    radii: list[float] = []
    for i in range(count):
        ripple = 0.5 + 0.5 * math.sin(phase * 3.0 + i * (2 * math.pi / count) * 2.0)
        radii.append(_clamp(0.12 + 0.88 * level * ripple))
    return radii
