"""Chat transcript view: message bubbles plus a composer row."""

from __future__ import annotations

from loguru import logger
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from assistant.ui import theme
from assistant.ui.theme import _rgba


def _message_bubble(text: str, *, is_user: bool) -> QWidget:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    fill = theme.USER_BUBBLE if is_user else theme.ASSISTANT_BUBBLE
    label.setStyleSheet(
        f"background: {_rgba(fill)}; border-radius: 14px; padding: 10px 14px;"
    )
    label.setMaximumWidth(300)

    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 2, 0, 2)
    if is_user:
        layout.addStretch(1)
        layout.addWidget(label)
    else:
        layout.addWidget(label)
        layout.addStretch(1)
    return row


class ChatView(QWidget):
    """Scrollable transcript + input; emits :attr:`submitted` on send."""

    submitted = Signal(str)

    def __init__(
        self, parent: QWidget | None = None, *, show_composer: bool = True,
        show_routing: bool = False,
    ) -> None:
        super().__init__(parent)
        self._input: QLineEdit | None = None
        self._show_routing = show_routing
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._messages_host = QWidget()
        self._messages = QVBoxLayout(self._messages_host)
        self._messages.setContentsMargins(2, 2, 2, 2)
        self._messages.addStretch(1)
        self._scroll.setWidget(self._messages_host)
        root.addWidget(self._scroll, 1)

        self._route = QLabel("")
        self._route.setObjectName("routebadge")
        self._route.setVisible(self._show_routing)
        root.addWidget(self._route)

        if show_composer:
            composer = QHBoxLayout()
            composer.setSpacing(8)
            self._input = QLineEdit()
            self._input.setObjectName("composer")
            self._input.setPlaceholderText("Ask me anything...")
            self._input.returnPressed.connect(self._submit)
            send = QPushButton("Send")
            send.setObjectName("send")
            send.clicked.connect(self._submit)
            composer.addWidget(self._input, 1)
            composer.addWidget(send)
            root.addLayout(composer)

    def _submit(self) -> None:
        if self._input is None:
            return
        text = self._input.text().strip()
        if text:
            self._input.clear()
            self.submitted.emit(text)

    def add_user(self, text: str) -> None:
        self._add(text, is_user=True)

    def add_assistant(self, text: str) -> None:
        self._add(text, is_user=False)

    def set_route(self, agent: str, reason: str) -> None:
        # Internal routing is a debug detail, not user-facing chat. It always
        # goes to the log (visible in the Phase-14 Logs viewer); the in-chat
        # badge only shows when routing debug is explicitly enabled.
        logger.debug("routed to {} - {}", agent, reason or "(no reason)")
        if self._show_routing:
            note = f" - {reason}" if reason else ""
            self._route.setText(f"routed to {agent}{note}")

    def set_debug_routing(self, enabled: bool) -> None:
        self._show_routing = enabled
        self._route.setVisible(enabled)
        if not enabled:
            self._route.setText("")

    def clear_route(self) -> None:
        self._route.setText("")

    def _add(self, text: str, *, is_user: bool) -> None:
        # Insert before the trailing stretch so messages stack top-down.
        self._messages.insertWidget(
            self._messages.count() - 1, _message_bubble(text, is_user=is_user)
        )
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def focus_input(self) -> None:
        if self._input is not None:
            self._input.setFocus()
