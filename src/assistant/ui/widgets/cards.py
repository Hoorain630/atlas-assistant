"""Floating widget cards for real data + a labelled 'coming soon' placeholder."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from assistant.ui import theme


class Card(QFrame):
    """A rounded secondary-surface panel with a title and a content column."""

    def __init__(self, title: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        theme.soft_shadow(self, blur=26, dy=4)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 16)
        self.body.setSpacing(6)
        self._title = QLabel(title)
        self._title.setObjectName("cardtitle")
        self.body.addWidget(self._title)

    def add(self, widget: QWidget) -> None:
        self.body.addWidget(widget)


def stat_card(title: str, value: str, *, hint: str = "") -> Card:
    """A card headlining one big number/value (e.g. '3 events today')."""
    card = Card(title)
    big = QLabel(value)
    big.setObjectName("cardbig")
    card.add(big)
    if hint:
        note = QLabel(hint)
        note.setObjectName("muted")
        note.setWordWrap(True)
        card.add(note)
    card.body.addStretch(1)
    return card


def list_card(title: str, lines: Iterable[str], *, empty: str = "Nothing yet.") -> Card:
    """A card listing real rows of text (falls back to an empty-state line)."""
    card = Card(title)
    rows = list(lines)
    if not rows:
        placeholder = QLabel(empty)
        placeholder.setObjectName("muted")
        card.add(placeholder)
    for row in rows:
        label = QLabel(row)
        label.setObjectName("muted")
        label.setWordWrap(True)
        card.add(label)
    card.body.addStretch(1)
    return card


def coming_soon(feature: str, description: str = "") -> QWidget:
    """A clearly-labelled placeholder for features with no backing yet."""
    holder = QWidget()
    column = QVBoxLayout(holder)
    column.setAlignment(Qt.AlignmentFlag.AlignCenter)
    column.setSpacing(10)
    badge = QLabel("COMING SOON")
    badge.setObjectName("comingsoon")
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title = QLabel(feature)
    title.setObjectName("h2")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    column.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
    column.addWidget(title)
    if description:
        note = QLabel(description)
        note.setObjectName("muted")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(note)
    return holder
