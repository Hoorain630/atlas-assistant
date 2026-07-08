"""Bubble <-> window controller transitions (offscreen)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from assistant.desktop.view_controller import ViewController  # noqa: E402
from assistant.desktop.view_state import ViewMode  # noqa: E402
from assistant.ui.widgets.bubble import AssistantBubble  # noqa: E402
from assistant.ui.widgets.chat_window import ChatWindow  # noqa: E402


def _controller(qtbot) -> ViewController:
    bubble = AssistantBubble()
    window = ChatWindow()
    qtbot.addWidget(bubble)
    qtbot.addWidget(window)
    return ViewController(bubble, window)


def test_starts_as_bubble_with_window_hidden(qtbot) -> None:
    controller = _controller(qtbot)
    assert controller.state.mode == ViewMode.BUBBLE
    assert not controller._window.isVisible()


def test_expand_shows_window_and_animates(qtbot) -> None:
    controller = _controller(qtbot)
    controller.expand()
    assert controller.state.mode == ViewMode.EXPANDING
    assert controller._window.isVisible()
    controller._after_expand()  # simulate the animation completing
    assert controller.state.mode == ViewMode.EXPANDED
    assert not controller._bubble.isVisible()


def test_collapse_returns_to_bubble(qtbot) -> None:
    controller = _controller(qtbot)
    controller.expand()
    controller._after_expand()
    controller.collapse()
    assert controller.state.mode == ViewMode.COLLAPSING
    controller._after_collapse()
    assert controller.state.mode == ViewMode.BUBBLE
    assert not controller._window.isVisible()


def test_expand_is_ignored_mid_animation(qtbot) -> None:
    controller = _controller(qtbot)
    controller.expand()  # -> EXPANDING
    controller.expand()  # ignored
    assert controller.state.mode == ViewMode.EXPANDING


def test_bubble_click_triggers_expand(qtbot) -> None:
    controller = _controller(qtbot)
    controller._bubble.clicked.emit()
    assert controller.state.mode == ViewMode.EXPANDING
