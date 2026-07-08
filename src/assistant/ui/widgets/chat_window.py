"""The expanded chat window: glass panel with header, transcript, visualizer."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from assistant.ui.widgets.chat import ChatView
from assistant.ui.widgets.glass import GlassWindow
from assistant.ui.widgets.visualizer import MicIndicator, VoiceVisualizer

WINDOW_SIZE = (400, 560)


class ChatWindow(GlassWindow):
    """Expanded assistant window wired to the chat view and visualizer."""

    submitted = Signal(str)
    collapseRequested = Signal()
    settingsRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.resize(*WINDOW_SIZE)

        header = QHBoxLayout()
        title = QLabel("Atlas")
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        self._mic = MicIndicator()
        admin = QPushButton("⚙")  # gear -> admin window
        admin.setObjectName("iconbtn")
        admin.setToolTip("Settings & admin")
        admin.clicked.connect(self.settingsRequested.emit)
        collapse = QPushButton("–")  # en dash "minimize to bubble"
        collapse.setObjectName("iconbtn")
        collapse.setToolTip("Collapse to bubble")
        collapse.clicked.connect(self.collapseRequested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._mic)
        header.addWidget(admin)
        header.addWidget(collapse)
        self.content_layout.addLayout(header)

        self._chat = ChatView()
        self._chat.submitted.connect(self.submitted.emit)
        self.content_layout.addWidget(self._chat, 1)

        self._visualizer = VoiceVisualizer()
        self.content_layout.addWidget(self._visualizer)

    # -- delegation to the child widgets -------------------------------------

    def add_user(self, text: str) -> None:
        self._chat.add_user(text)

    def add_assistant(self, text: str) -> None:
        self._chat.add_assistant(text)

    def set_route(self, agent: str, reason: str) -> None:
        self._chat.set_route(agent, reason)

    def set_voice_state(self, state: str) -> None:
        self._visualizer.set_state(state)
        self._mic.set_state(state)

    def focus_input(self) -> None:
        self._chat.focus_input()

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if getattr(event, "key", lambda: None)() == Qt.Key.Key_Escape:
            self.collapseRequested.emit()
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]
