"""GUI approval for risky tool calls: the missing ConfirmationProvider.

:class:`QtConfirmer` implements the Phase-6 :class:`ConfirmationProvider`
protocol for the desktop shell: each ``confirm``/``dangerous`` tool call shows
a small always-on-top glass dialog (action, risk badge, argument preview,
Allow/Deny) and resolves an asyncio future from the buttons - possible because
qasync runs Qt and asyncio on one loop.

Fail-closed by construction: Deny is the default-focused button, Esc/closing
the dialog denies, and the registry's own timeout still applies - if the user
never answers, the coroutine is cancelled and the action is denied.
"""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from assistant.security.confirm import ConfirmationRequest
from assistant.ui.widgets.glass import GlassWindow


class ConfirmDialog(GlassWindow):
    """A frameless, always-on-top approval card for one risky action."""

    decided = Signal(bool)

    def __init__(self, request: ConfirmationRequest) -> None:
        super().__init__(radius=18, on_top=True)
        self.setFixedWidth(420)

        title = QLabel("Approve this action?")
        title.setObjectName("h2")
        badge = QLabel(request.risk.upper())
        badge.setObjectName(
            "confirm-danger" if request.risk == "dangerous" else "confirm-risk"
        )
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(badge)
        self.content_layout.addLayout(header)

        action = QLabel(f"Atlas wants to run:  {request.action}")
        action.setObjectName("h2")
        action.setWordWrap(True)
        self.content_layout.addWidget(action)

        params = QLabel(request.params_preview or "(no arguments)")
        params.setObjectName("confirm-params")
        params.setWordWrap(True)
        params.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content_layout.addWidget(params)

        note = QLabel("Denies automatically if you don't answer.")
        note.setObjectName("muted")
        self.content_layout.addWidget(note)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.deny_button = QPushButton("Deny")
        self.deny_button.setObjectName("send")
        self.deny_button.clicked.connect(lambda: self._decide(False))
        self.allow_button = QPushButton("Allow")
        self.allow_button.setObjectName(
            "confirm-allow-danger" if request.risk == "dangerous" else "iconbtn"
        )
        self.allow_button.clicked.connect(lambda: self._decide(True))
        buttons.addWidget(self.allow_button)
        buttons.addWidget(self.deny_button)
        self.content_layout.addLayout(buttons)

        self._decided = False
        self.deny_button.setDefault(True)  # safety: Enter denies, never approves

    def _decide(self, approved: bool) -> None:
        if not self._decided:
            self._decided = True
            self.decided.emit(approved)
        self.hide()

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if getattr(event, "key", lambda: None)() == Qt.Key.Key_Escape:
            self._decide(False)
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]

    def closeEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        self._decide(False)  # closing without answering is a denial
        super().closeEvent(event)  # type: ignore[arg-type]


class QtConfirmer:
    """ConfirmationProvider that shows :class:`ConfirmDialog` per request.

    Requests are serialized (one dialog at a time). The registry's
    ``confirm_timeout_seconds`` bounds the wait: on timeout our coroutine is
    cancelled, the dialog is torn down, and the action is denied.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.active: ConfirmDialog | None = None  # exposed for tests

    async def confirm(self, request: ConfirmationRequest) -> bool:
        async with self._lock:
            future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
            dialog = ConfirmDialog(request)
            dialog.decided.connect(
                lambda ok: future.set_result(ok) if not future.done() else None
            )
            self.active = dialog
            self._present(dialog)
            try:
                return await future
            finally:
                self.active = None
                dialog.decided.disconnect()
                dialog.hide()
                dialog.deleteLater()

    def _present(self, dialog: ConfirmDialog) -> None:
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        screen = dialog.screen()
        if screen is not None:  # center on the current screen
            geo = screen.availableGeometry()
            dialog.adjustSize()
            dialog.move(
                geo.center().x() - dialog.width() // 2,
                geo.center().y() - dialog.height() // 2,
            )
        dialog.deny_button.setFocus()
