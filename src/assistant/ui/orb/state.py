"""Orb state machine + crossfade timing (pure, unit-tested, no Qt).

The Phase-11 voice pipeline emits ``idle | listening | processing | speaking
| interrupted``; the orb has four visual states ``idle | listening | thinking
| speaking``. :func:`map_voice_state` bridges them, and
:class:`CrossfadeController` tracks a timed blend from the previous state's
clip/glow to the current one so state changes never jump-cut.
"""

from __future__ import annotations

ORB_STATES = ("idle", "listening", "thinking", "speaking")

# Voice pipeline state -> orb visual state.
_VOICE_TO_ORB = {
    "idle": "idle",
    "listening": "listening",
    "processing": "thinking",
    "thinking": "thinking",
    "speaking": "speaking",
    "interrupted": "listening",  # user cut in -> we're listening again
}

DEFAULT_CROSSFADE_SECONDS = 0.45


def map_voice_state(voice_state: str) -> str:
    """Map a voice-pipeline state to one of :data:`ORB_STATES` (default idle)."""
    return _VOICE_TO_ORB.get(voice_state, "idle")


class CrossfadeController:
    """Tracks the current orb state and a timed crossfade from the previous one.

    ``blend()`` returns ``(from_state, to_state, t)`` where ``t`` runs 0->1;
    the view paints ``from_state`` at ``1-t`` over ``to_state`` at ``t``.
    """

    def __init__(
        self, *, duration: float = DEFAULT_CROSSFADE_SECONDS, initial: str = "idle"
    ) -> None:
        if duration <= 0:
            raise ValueError("duration must be positive")
        self._duration = duration
        self._state = initial
        self._previous = initial
        self._progress = 1.0  # start fully settled on the initial state

    @property
    def state(self) -> str:
        return self._state

    @property
    def previous(self) -> str:
        return self._previous

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def is_crossfading(self) -> bool:
        return self._progress < 1.0

    def transition_to(self, state: str) -> bool:
        """Begin a crossfade to *state*. No-op if already there; returns started."""
        if state == self._state:
            return False
        # If a fade is still running, the in-flight target becomes the new
        # "from" so the blend stays continuous.
        self._previous = self._state
        self._state = state
        self._progress = 0.0
        return True

    def advance(self, dt: float) -> bool:
        """Advance the crossfade by *dt* seconds; returns True while animating."""
        if self._progress >= 1.0:
            return False
        self._progress = min(1.0, self._progress + max(0.0, dt) / self._duration)
        return self._progress < 1.0

    def blend(self) -> tuple[str, str, float]:
        """Return ``(from_state, to_state, t)`` for the view to composite."""
        return self._previous, self._state, self._progress
