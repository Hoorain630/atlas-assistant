"""Notification center: a right-docked panel fed by real bus events.

The AtlasWindow calls :meth:`add` from real signals (reminders/alarms firing,
timers, Pomodoro phase changes) - it never shows placeholder data.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from assistant.ui import theme


class NotificationCenter(QFrame):
    """A slide-in panel listing notifications, newest first."""

    countChanged = Signal(int)

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notifpanel")
        self.setFixedWidth(300)
        theme.soft_shadow(self, blur=40, dy=8)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Notifications")
        title.setObjectName("h2")
        clear = QPushButton("Clear")
        clear.setObjectName("iconbtn")
        clear.clicked.connect(self.clear)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(clear)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._host = QWidget()
        self._list = QVBoxLayout(self._host)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(8)
        self._empty = QLabel("No notifications yet.")
        self._empty.setObjectName("muted")
        self._list.addWidget(self._empty)
        self._list.addStretch(1)
        scroll.setWidget(self._host)
        root.addWidget(scroll, 1)
        self.hide()

    @property
    def count(self) -> int:
        return max(0, self._list.count() - 2)  # minus the empty label + stretch

    def add(self, title: str, body: str = "") -> None:
        self._empty.hide()
        item = QFrame()
        item.setObjectName("notifitem")
        column = QVBoxLayout(item)
        column.setContentsMargins(12, 10, 12, 10)
        column.setSpacing(2)
        heading = QLabel(title)
        heading.setObjectName("notiftitle")
        heading.setWordWrap(True)
        column.addWidget(heading)
        if body:
            detail = QLabel(body)
            detail.setObjectName("muted")
            detail.setWordWrap(True)
            column.addWidget(detail)
        self._list.insertWidget(0, item)  # newest first
        self.countChanged.emit(self.count)

    def clear(self) -> None:
        while self.count > 0:
            item = self._list.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._empty.show()
        self.countChanged.emit(0)

    def toggle(self) -> None:
        self.setVisible(not self.isVisible())
        if self.isVisible():
            self.raise_()
