"""Pure bubble <-> window state machine (no Qt)."""

from __future__ import annotations

from assistant.desktop.view_state import ViewMode, ViewStateMachine


def test_starts_as_bubble() -> None:
    sm = ViewStateMachine()
    assert sm.mode == ViewMode.BUBBLE
    assert not sm.is_expanded and not sm.is_animating


def test_expand_then_finish() -> None:
    sm = ViewStateMachine()
    assert sm.request_expand() is True
    assert sm.mode == ViewMode.EXPANDING and sm.is_animating
    sm.finish()
    assert sm.mode == ViewMode.EXPANDED and sm.is_expanded


def test_collapse_then_finish() -> None:
    sm = ViewStateMachine()
    sm.request_expand()
    sm.finish()
    assert sm.request_collapse() is True
    assert sm.mode == ViewMode.COLLAPSING
    sm.finish()
    assert sm.mode == ViewMode.BUBBLE


def test_expand_ignored_while_animating() -> None:
    sm = ViewStateMachine()
    sm.request_expand()
    assert sm.request_expand() is False  # already expanding
    assert sm.request_collapse() is False  # can't collapse mid-expand


def test_collapse_ignored_from_bubble() -> None:
    assert ViewStateMachine().request_collapse() is False


def test_toggle_actions() -> None:
    sm = ViewStateMachine()
    assert sm.toggle() == "expand"
    assert sm.toggle() == "ignore"  # mid-animation
    sm.finish()
    assert sm.toggle() == "collapse"
    sm.finish()
    assert sm.toggle() == "expand"
