"""Widget behavior under an offscreen QApplication (pytest-qt)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402

from assistant.ui.widgets.bubble import AssistantBubble  # noqa: E402
from assistant.ui.widgets.chat import ChatView  # noqa: E402
from assistant.ui.widgets.chat_window import ChatWindow  # noqa: E402
from assistant.ui.widgets.visualizer import MicIndicator, VoiceVisualizer  # noqa: E402


def test_visualizer_tracks_state(qtbot) -> None:
    viz = VoiceVisualizer()
    qtbot.addWidget(viz)
    assert viz.state == "idle"
    viz.set_state("speaking")
    assert viz.state == "speaking"
    viz.set_state("nonsense")  # invalid -> unchanged
    assert viz.state == "speaking"


def test_mic_indicator_lights_on_listening(qtbot) -> None:
    mic = MicIndicator()
    qtbot.addWidget(mic)
    mic.set_state("listening")
    assert mic._active is True
    mic.set_state("idle")
    assert mic._active is False


def test_chat_view_submits_and_clears(qtbot) -> None:
    view = ChatView()
    qtbot.addWidget(view)
    view._input.setText("hello there")
    with qtbot.waitSignal(view.submitted, timeout=500) as blocker:
        view._submit()
    assert blocker.args == ["hello there"]
    assert view._input.text() == ""


def test_chat_view_ignores_blank(qtbot) -> None:
    view = ChatView()
    qtbot.addWidget(view)
    view._input.setText("   ")
    fired: list[str] = []
    view.submitted.connect(fired.append)
    view._submit()
    assert fired == []


def test_chat_window_adds_messages(qtbot) -> None:
    window = ChatWindow()
    qtbot.addWidget(window)
    before = window._chat._messages.count()
    window.add_user("hi")
    window.add_assistant("hello!")
    assert window._chat._messages.count() == before + 2


def test_chat_window_voice_state_updates_visualizer(qtbot) -> None:
    window = ChatWindow()
    qtbot.addWidget(window)
    window.set_voice_state("listening")
    assert window._visualizer.state == "listening"
    assert window._mic._active is True


def test_bubble_click_vs_drag(qtbot) -> None:
    bubble = AssistantBubble()
    qtbot.addWidget(bubble)
    clicks: list[bool] = []
    bubble.clicked.connect(lambda: clicks.append(True))

    class _Release:
        def button(self) -> Qt.MouseButton:
            return Qt.MouseButton.LeftButton

    # A press with no movement -> click.
    bubble._press_pos = QPoint(0, 0)
    bubble._moved = False
    bubble.mouseReleaseEvent(_Release())  # type: ignore[arg-type]
    assert clicks == [True]

    # A press flagged as a drag -> no click.
    bubble._press_pos = QPoint(0, 0)
    bubble._moved = True
    bubble.mouseReleaseEvent(_Release())  # type: ignore[arg-type]
    assert clicks == [True]  # unchanged
