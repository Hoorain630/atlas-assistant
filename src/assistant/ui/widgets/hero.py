"""Home hero composition pieces: atmosphere, greeting, action row, side cards.

Rebuilds the Home dashboard to match the Atlas mood board - a full-bleed
atmospheric background, a large centered orb, a personalized greeting, an
action-shortcut row, and floating Focus / Today cards. Every card stays wired
to real data (empty states, never placeholder content).
"""

from __future__ import annotations

import getpass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from assistant.ui import theme

# (label, glyph, search prefix) - clicking primes the search bar, so the action
# routes through the real agent pipeline rather than doing anything fake.
ACTIONS: list[tuple[str, str, str]] = [
    ("Write", "✎", "Write "),
    ("Analyze", "◫", "Analyze "),
    ("Organize", "▤", "Organize "),
    ("Create", "✦", "Create "),
    ("Plan", "◷", "Plan "),
    ("Automate", "⚙", "Automate "),
]


def display_name() -> str:
    """The real signed-in user's name (never a placeholder like 'Alina')."""
    try:
        raw = getpass.getuser().strip()
    except Exception:
        raw = ""
    return raw[:1].upper() + raw[1:] if raw else "there"


def greeting_text(now: datetime | None = None, *, name: str | None = None) -> str:
    hour = (now or datetime.now()).hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    return f"Good {part}, {name or display_name()}."


def _bg_image() -> QImage | None:
    """Optional full-bleed backdrop: assets/backgrounds/home.(jpg|png)."""
    base = Path(__file__).resolve().parents[3] / "assets" / "backgrounds"
    for name in ("home.jpg", "home.png"):
        candidate = base / name
        if candidate.is_file():
            image = QImage(str(candidate))
            if not image.isNull():
                return image
    return None


def paint_atmosphere(painter: QPainter, rect: QRectF) -> None:
    """Full-bleed soft landscape/gradient behind the hero (theme-aware).

    Painting is expected to be clipped by the caller (e.g. to the window's
    rounded content rect).
    """
    image = _bg_image()
    if image is not None:
        scaled = image.scaled(
            rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawImage(rect, scaled)
        return

    gradient = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
    if theme.active().is_dark:
        gradient.setColorAt(0.0, QColor(0x1B, 0x1A, 0x24))
        gradient.setColorAt(0.55, QColor(0x24, 0x20, 0x2E))
        gradient.setColorAt(1.0, QColor(0x17, 0x16, 0x1F))
        bloom = QColor(0xEB, 0xC1, 0xC6, 60)
    else:
        gradient.setColorAt(0.0, QColor(0xE9, 0xE4, 0xEF))   # soft lavender sky
        gradient.setColorAt(0.42, QColor(0xF2, 0xE4, 0xE6))  # pink haze
        gradient.setColorAt(0.58, QColor(0xF9, 0xF1, 0xEE))  # bright horizon
        gradient.setColorAt(1.0, QColor(0xEC, 0xE8, 0xEE))   # cool water
        bloom = QColor(255, 250, 252, 170)
    painter.fillRect(rect, gradient)

    # Soft bloom behind where the orb sits (biased right of the sidebar).
    center_x = rect.left() + rect.width() * 0.56
    center_y = rect.top() + rect.height() * 0.44
    radius = max(rect.width(), rect.height()) * 0.5
    radial = QRadialGradient(center_x, center_y, radius)
    radial.setColorAt(0.0, bloom)
    radial.setColorAt(1.0, QColor(bloom.red(), bloom.green(), bloom.blue(), 0))
    painter.fillRect(rect, radial)


class ActionShortcuts(QWidget):
    """The Write / Analyze / Organize / Create / Plan / Automate icon row."""

    triggered = Signal(str)  # emits the search prefix for the chosen action

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        for label, glyph, prefix in ACTIONS:
            row.addWidget(self._button(label, glyph, prefix))

    def _button(self, label: str, glyph: str, prefix: str) -> QWidget:
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(5)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        button = QPushButton(glyph)
        button.setObjectName("action-btn")
        button.setFixedSize(52, 52)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(label)
        button.clicked.connect(lambda _=False, p=prefix: self.triggered.emit(p))
        caption = QLabel(label)
        caption.setObjectName("action-label")
        caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(caption)
        return holder


class HeroCard(QFrame):
    """A floating frosted card that sits over the atmospheric background."""

    def __init__(self, title: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("herocard")
        theme.soft_shadow(self, blur=34, dy=8)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 16)
        self.body.setSpacing(8)
        heading = QLabel(title.upper())
        heading.setObjectName("herocard-title")
        self.body.addWidget(heading)


class FocusCard(HeroCard):
    """Live Focus/Pomodoro status (real state, no fabricated countdown)."""

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__("Focus", parent=parent)
        self.setFixedWidth(210)
        self._headline = QLabel("Deep work")
        self._headline.setObjectName("herocard-big")
        self._status = QLabel("Ready when you are.")
        self._status.setObjectName("muted")
        self._status.setWordWrap(True)
        self.body.addWidget(self._headline)
        self.body.addWidget(self._status)
        self.body.addStretch(1)

    def set_status(self, text: str) -> None:
        self._status.setText(text)


class TodayCard(HeroCard):
    """Today's schedule from the real local calendar (empty state when 0)."""

    def __init__(self, *, parent: QWidget | None = None) -> None:
        super().__init__("Today", parent=parent)
        self.setFixedWidth(210)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(6)
        self.body.addLayout(self._rows)
        self.body.addStretch(1)
        self.set_events([])

    def set_events(self, lines: list[str]) -> None:
        while self._rows.count():
            item = self._rows.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)  # detach now so it's gone immediately
                widget.deleteLater()
        if not lines:
            empty = QLabel("Nothing scheduled today.")
            empty.setObjectName("muted")
            empty.setWordWrap(True)
            self._rows.addWidget(empty)
            return
        for line in lines[:4]:
            label = QLabel(line)
            label.setObjectName("muted")
            label.setWordWrap(True)
            self._rows.addWidget(label)


class ConversationPanel(QFrame):
    """The chat transcript in an intentional floating panel (hidden until used)."""

    dismissed = Signal()

    def __init__(self, chat: QWidget, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("convpanel")
        theme.soft_shadow(self, blur=40, dy=10)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 12)
        root.setSpacing(6)
        header = QHBoxLayout()
        title = QLabel("Conversation")
        title.setObjectName("herocard-title")
        close = QPushButton("✕")
        close.setObjectName("iconbtn")
        close.setFixedSize(24, 24)
        close.clicked.connect(self.dismissed.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        root.addLayout(header)
        root.addWidget(chat, 1)
        self.hide()
