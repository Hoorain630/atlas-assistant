"""Smooth bubble <-> chat-window transitions.

Drives the pure :class:`ViewStateMachine` and runs parallel geometry + opacity
animations so the chat window grows out of the bubble (and shrinks back into
it) with a soft fade.
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
)
from PySide6.QtWidgets import QApplication

from assistant.desktop.view_state import ViewStateMachine
from assistant.ui.widgets.bubble import AssistantBubble
from assistant.ui.widgets.chat_window import WINDOW_SIZE, ChatWindow

_DURATION_MS = 260


class ViewController(QObject):
    """Owns the bubble and window and animates between them."""

    def __init__(self, bubble: AssistantBubble, window: ChatWindow) -> None:
        super().__init__()
        self._bubble = bubble
        self._window = window
        self._state = ViewStateMachine()
        self._anim: QParallelAnimationGroup | None = None

        bubble.clicked.connect(self.expand)
        window.collapseRequested.connect(self.collapse)
        window.hide()

    @property
    def state(self) -> ViewStateMachine:
        return self._state

    def show_bubble(self) -> None:
        screen = QApplication.primaryScreen().availableGeometry()
        margin = 16
        self._bubble.move(
            screen.right() - self._bubble.width() + margin,
            screen.bottom() - self._bubble.height() + margin,
        )
        self._bubble.setWindowOpacity(1.0)
        self._bubble.show()

    def expand(self) -> None:
        if not self._state.request_expand():
            return
        small, full = self._geometry_pair()
        self._window.setWindowOpacity(0.0)
        self._window.setGeometry(small)
        self._window.show()
        self._window.raise_()
        self._window.focus_input()
        self._run(
            window_from=small,
            window_to=full,
            window_opacity=(0.0, 1.0),
            bubble_opacity=(1.0, 0.0),
            on_done=self._after_expand,
        )

    def collapse(self) -> None:
        if not self._state.request_collapse():
            return
        small, _full = self._geometry_pair()
        self._bubble.setWindowOpacity(0.0)
        self._bubble.show()
        self._run(
            window_from=self._window.geometry(),
            window_to=small,
            window_opacity=(1.0, 0.0),
            bubble_opacity=(0.0, 1.0),
            on_done=self._after_collapse,
        )

    # -- internals -----------------------------------------------------------

    def _geometry_pair(self) -> tuple[QRect, QRect]:
        center = self._bubble.frameGeometry().center()
        full = QRect(QPoint(0, 0), QSize(*WINDOW_SIZE))
        full.moveCenter(center)
        _clamp_to_screen(full, self._bubble)
        small = QRect(QPoint(0, 0), self._bubble.size())
        small.moveCenter(full.center())
        return small, full

    def _run(
        self,
        *,
        window_from: QRect,
        window_to: QRect,
        window_opacity: tuple[float, float],
        bubble_opacity: tuple[float, float],
        on_done: object,
    ) -> None:
        group = QParallelAnimationGroup(self)

        geo = QPropertyAnimation(self._window, b"geometry")
        geo.setDuration(_DURATION_MS)
        geo.setStartValue(window_from)
        geo.setEndValue(window_to)
        geo.setEasingCurve(QEasingCurve.Type.OutCubic)
        group.addAnimation(geo)

        win_fade = QPropertyAnimation(self._window, b"windowOpacity")
        win_fade.setDuration(_DURATION_MS)
        win_fade.setStartValue(window_opacity[0])
        win_fade.setEndValue(window_opacity[1])
        group.addAnimation(win_fade)

        bub_fade = QPropertyAnimation(self._bubble, b"windowOpacity")
        bub_fade.setDuration(_DURATION_MS)
        bub_fade.setStartValue(bubble_opacity[0])
        bub_fade.setEndValue(bubble_opacity[1])
        group.addAnimation(bub_fade)

        group.finished.connect(on_done)
        self._anim = group
        group.start()

    def _after_expand(self) -> None:
        self._bubble.hide()
        self._state.finish()
        self._anim = None

    def _after_collapse(self) -> None:
        self._window.hide()
        self._bubble.setWindowOpacity(1.0)
        self._state.finish()
        self._anim = None


def _clamp_to_screen(rect: QRect, ref_widget: object) -> None:
    screen = QApplication.primaryScreen().availableGeometry()
    if rect.right() > screen.right():
        rect.moveRight(screen.right())
    if rect.bottom() > screen.bottom():
        rect.moveBottom(screen.bottom())
    if rect.left() < screen.left():
        rect.moveLeft(screen.left())
    if rect.top() < screen.top():
        rect.moveTop(screen.top())
