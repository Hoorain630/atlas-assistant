"""TTS-amplitude helpers for the speaking ring (pure, unit-tested).

:func:`rms` turns a block of PCM samples into a 0..1 level; :class:`AmplitudeEnvelope`
smooths those into ring motion with a fast attack / slow release so the ring
snaps to speech onsets but settles gently - and decays to zero when audio
stops, without any per-frame audio needed.
"""

from __future__ import annotations

import math
from collections.abc import Iterable


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if value < lo else hi if value > hi else value


def rms(samples: Iterable[float], *, gain: float = 1.0) -> float:
    """Root-mean-square level of *samples*, scaled by *gain*, clamped to 0..1."""
    total = 0.0
    count = 0
    for sample in samples:
        total += float(sample) * float(sample)
        count += 1
    if count == 0:
        return 0.0
    return _clamp(math.sqrt(total / count) * gain)


class AmplitudeEnvelope:
    """Attack/release envelope follower over a 0..1 amplitude signal."""

    def __init__(self, *, attack: float = 0.6, release: float = 0.12) -> None:
        self._attack = _clamp(attack, 0.0, 1.0)
        self._release = _clamp(release, 0.0, 1.0)
        self._level = 0.0

    @property
    def level(self) -> float:
        return self._level

    def push(self, target: float) -> float:
        """Move toward *target* (fast when rising, slow when falling)."""
        target = _clamp(target)
        coeff = self._attack if target > self._level else self._release
        self._level += (target - self._level) * coeff
        if self._level < 1e-4:
            self._level = 0.0
        return self._level

    def decay(self) -> float:
        """Relax toward silence by one release step (call when not speaking)."""
        return self.push(0.0)

    def reset(self) -> None:
        self._level = 0.0
