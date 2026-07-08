"""The floating, always-on-top assistant bubble.

A small circular glass orb that sits on top of everything. Click it to open
the chat window; drag it to move. It carries a compact visualizer ring so it
subtly reacts to the assistant's state even when collapsed.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QRadialGradient
from PySide6.QtWidgets import QMenu

from assistant.ui import theme
from assistant.ui.widgets.glass import GlassWindow

_DIAMETER = 72
_DRAG_THRESHOLD = 6


class AssistantBubble(GlassWindow):
    """Frameless circular orb; emits :attr:`clicked` on a click (not a drag)."""

    clicked = Signal()
    quitRequested = Signal()

    def __init__(self) -> None:
        super().__init__(radius=_DIAMETER // 2)
        size = _DIAMETER + theme.SHADOW_MARGIN * 2
        self.setFixedSize(size, size)
        self._state = "idle"
        self._press_pos: QPoint | None = None
        self._moved = False

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        center = self.rect().center()
        radius = _DIAMETER / 2

        # Soft layered shadow beneath the orb.
        for i in range(10, 0, -1):
            spread = i * 1.4
            painter.setBrush(QColor(0, 0, 0, 5))
            painter.drawEllipse(center + QPoint(0, 5), radius + spread, radius + spread)

        gradient = QRadialGradient(center.x(), center.y() - 6, radius * 1.4)
        accent = theme.ACCENT if self._state in ("listening", "speaking") else theme.ACCENT_SOFT
        top = QColor(accent)
        top.setAlpha(235)
        gradient.setColorAt(0.0, top)
        bottom = QColor(theme.GLASS_BOTTOM)
        bottom.setAlpha(235)
        gradient.setColorAt(1.0, bottom)
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, radius, radius)

        # Inner glyph: a soft ring that reads as "assistant".
        ring = QColor(255, 255, 255, 210)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = painter.pen()
        pen.setColor(ring)
        pen.setWidth(3)
        painter.setPen(pen)
        painter.drawEllipse(center, radius * 0.34, radius * 0.34)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._moved = False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if self._press_pos is None:
            return
        target = event.globalPosition().toPoint() - self._press_pos
        if (target - self.pos()).manhattanLength() > _DRAG_THRESHOLD:
            self._moved = True
        self.move(target)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None:
            if not self._moved:
                self.clicked.emit()
            self._press_pos = None

    def contextMenuEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        menu = QMenu(self)
        menu.addAction("Open chat", self.clicked.emit)
        menu.addAction("Quit Atlas", self.quitRequested.emit)
        menu.exec(event.globalPos())  # type: ignore[attr-defined]
