"""Bubble <-> chat-window view state machine (pure, no Qt).

Kept free of PySide6 so the transition logic is unit-testable without a
display. The controller drives the actual animations off these transitions.
"""

from __future__ import annotations

from enum import StrEnum


class ViewMode(StrEnum):
    BUBBLE = "bubble"
    EXPANDING = "expanding"
    EXPANDED = "expanded"
    COLLAPSING = "collapsing"


class ViewStateMachine:
    """Tracks whether the shell shows the bubble or the expanded window."""

    def __init__(self) -> None:
        self._mode = ViewMode.BUBBLE

    @property
    def mode(self) -> ViewMode:
        return self._mode

    @property
    def is_animating(self) -> bool:
        return self._mode in (ViewMode.EXPANDING, ViewMode.COLLAPSING)

    @property
    def is_expanded(self) -> bool:
        return self._mode == ViewMode.EXPANDED

    def request_expand(self) -> bool:
        """Begin expanding; ignored unless currently a settled bubble."""
        if self._mode == ViewMode.BUBBLE:
            self._mode = ViewMode.EXPANDING
            return True
        return False

    def request_collapse(self) -> bool:
        """Begin collapsing; ignored unless currently a settled window."""
        if self._mode == ViewMode.EXPANDED:
            self._mode = ViewMode.COLLAPSING
            return True
        return False

    def finish(self) -> None:
        """Mark the in-flight animation complete."""
        if self._mode == ViewMode.EXPANDING:
            self._mode = ViewMode.EXPANDED
        elif self._mode == ViewMode.COLLAPSING:
            self._mode = ViewMode.BUBBLE

    def toggle(self) -> str:
        """Flip between bubble and window; returns the action taken.

        One of ``"expand"``, ``"collapse"``, or ``"ignore"`` (mid-animation).
        """
        if self._mode == ViewMode.BUBBLE:
            self.request_expand()
            return "expand"
        if self._mode == ViewMode.EXPANDED:
            self.request_collapse()
            return "collapse"
        return "ignore"
