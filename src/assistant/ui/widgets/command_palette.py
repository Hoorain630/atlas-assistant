"""Ctrl+K command palette: fuzzy-filter commands or fall through to 'Ask Atlas'."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from assistant.ui import theme

_ASK = "__ask__"


class CommandPalette(QFrame):
    """Centered overlay listing commands; Enter runs the top match.

    Anything that matches no command becomes an "Ask Atlas: <text>" action so
    the palette doubles as a quick way to talk to the assistant.
    """

    chosen = Signal(str)  # a command key
    asked = Signal(str)   # free-text routed to the agent pipeline

    def __init__(self, commands: list[tuple[str, str]], *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("palette")
        self.setFixedWidth(440)
        theme.soft_shadow(self, blur=48, dy=12)
        self._commands = commands

        column = QVBoxLayout(self)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(8)
        self._input = QLineEdit()
        self._input.setObjectName("search")
        self._input.setPlaceholderText("Type a command, or ask Atlas anything…")
        self._input.textChanged.connect(self._repopulate)
        self._input.returnPressed.connect(self._activate)
        column.addWidget(self._input)

        self._list = QListWidget()
        self._list.setFixedHeight(240)
        self._list.itemActivated.connect(lambda _i: self._activate())
        column.addWidget(self._list)
        self.hide()

    def open(self) -> None:
        self._input.clear()
        self._repopulate("")
        self._recenter()
        self.show()
        self.raise_()
        self._input.setFocus()

    def _repopulate(self, text: str) -> None:
        needle = text.strip().lower()
        self._list.clear()
        matched = 0
        for label, key in self._commands:
            if needle and needle not in label.lower():
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self._list.addItem(item)
            matched += 1
        if needle and matched == 0:
            item = QListWidgetItem(f"Ask Atlas:  “{text.strip()}”")
            item.setData(Qt.ItemDataRole.UserRole, _ASK)
            self._list.addItem(item)
        if self._list.count():
            self._list.setCurrentRow(0)

    def _activate(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        self.hide()
        if key == _ASK:
            self.asked.emit(self._input.text().strip())
        else:
            self.chosen.emit(key)

    def _recenter(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        x = (parent.width() - self.width()) // 2
        self.move(max(0, x), 96)

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if getattr(event, "key", lambda: None)() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]
