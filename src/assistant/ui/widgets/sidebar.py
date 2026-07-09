"""Left navigation sidebar: Home, Focus, Calendar, Apps, Settings."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# (key, label, glyph). Keys map to pages in the AtlasWindow stack.
NAV_ITEMS = [
    ("home", "Home", "⌂"),
    ("focus", "Focus", "◎"),
    ("calendar", "Calendar", "▤"),
    ("apps", "Apps", "▦"),
    ("settings", "Settings", "⚙"),
]


class Sidebar(QWidget):
    """Vertical nav; emits :attr:`navigate` with the selected page key."""

    navigate = Signal(str)

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(168)
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 8, 10, 12)
        column.setSpacing(4)

        wordmark = QLabel("Atlas")
        wordmark.setObjectName("h1")
        wordmark.setContentsMargins(8, 6, 0, 10)
        column.addWidget(wordmark)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        for key, label, glyph in NAV_ITEMS:
            button = QPushButton(f"  {glyph}   {label}")
            button.setObjectName("navitem")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, k=key: self.navigate.emit(k))
            self._group.addButton(button)
            self._buttons[key] = button
            column.addWidget(button)

        column.addStretch(1)
        self.select("home")

    def select(self, key: str) -> None:
        button = self._buttons.get(key)
        if button is not None and not button.isChecked():
            button.setChecked(True)

    @property
    def current(self) -> str:
        for key, button in self._buttons.items():
            if button.isChecked():
                return key
        return "home"
