"""Voice visualizer + mic indicator, driven by the assistant's live I/O state.

``set_state`` takes the Phase-11 voice states (idle/listening/processing/
speaking/interrupted). A timer advances an animation phase and the bars are
painted from :func:`bar_levels`; the mic dot lights up while listening.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from assistant.ui import theme
from assistant.ui.widgets.levels import bar_levels

_STATE_COLORS = {
    "idle": theme.SUBTEXT,
    "listening": theme.ACCENT,
    "processing": theme.ACCENT_SOFT,
    "speaking": theme.ACCENT,
    "interrupted": QColor(240, 130, 130),
}


class VoiceVisualizer(QWidget):
    """A row of soft bars whose motion reflects the current voice state."""

    def __init__(self, *, bars: int = 22, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bars = bars
        self._state = "idle"
        self._phase = 0.0
        self._levels = bar_levels("idle", 0.0, bars)
        self.setMinimumHeight(48)
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 fps
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def sizeHint(self) -> QSize:
        return QSize(220, 56)

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        if state in _STATE_COLORS and state != self._state:
            self._state = state
            self.update()

    def _tick(self) -> None:
        self._phase += 0.14
        self._levels = bar_levels(self._state, self._phase, self._bars)
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = _STATE_COLORS.get(self._state, theme.SUBTEXT)
        width = self.width()
        height = self.height()
        gap = 4.0
        bar_w = max(2.0, (width - gap * (self._bars + 1)) / self._bars)
        mid = height / 2
        for i, level in enumerate(self._levels):
            bar_h = max(3.0, level * (height - 8))
            x = gap + i * (bar_w + gap)
            y = mid - bar_h / 2
            path = QPainterPath()
            path.addRoundedRect(x, y, bar_w, bar_h, bar_w / 2, bar_w / 2)
            fill = QColor(color)
            fill.setAlpha(120 + int(120 * level))
            painter.fillPath(path, fill)


class MicIndicator(QWidget):
    """A small mic dot that glows when the assistant is listening."""

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active = False
        self.setFixedSize(28, 28)

    def set_state(self, state: str) -> None:
        active = state == "listening"
        if active != self._active:
            self._active = active
            self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = theme.ACCENT if self._active else theme.SUBTEXT
        if self._active:
            halo = QColor(color)
            halo.setAlpha(60)
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(self.rect().center(), 13, 13)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(self.rect().center(), 6, 6)
