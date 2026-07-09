"""Custom Windows-style window chrome: minimize / maximize / close, right-aligned."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget


class WindowControls(QWidget):
    """Three right-aligned Windows-style controls (not macOS traffic lights)."""

    minimizeRequested = Signal()
    maximizeRequested = Signal()
    closeRequested = Signal()

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        specs = [
            ("–", "winmin", self.minimizeRequested),   # en dash
            ("☐", "winmax", self.maximizeRequested),   # ballot box
            ("✕", "winclose", self.closeRequested),    # multiplication x
        ]
        for glyph, name, signal in specs:
            button = QPushButton(glyph)
            button.setObjectName(name)
            button.setFixedSize(32, 26)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(signal.emit)
            row.addWidget(button)


class TitleBar(QWidget):
    """A draggable top strip that moves its top-level window and hosts controls.

    Content (search bar, buttons, the window controls) is added to
    :attr:`row`; empty areas of the bar drag the window.
    """

    def __init__(self, target: QWidget, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._target = target
        self._press: QPoint | None = None
        self.setFixedHeight(52)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(8, 4, 8, 4)
        self.row.setSpacing(8)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint() - self._target.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if self._press is not None:
            self._target.move(event.globalPosition().toPoint() - self._press)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        self._press = None
