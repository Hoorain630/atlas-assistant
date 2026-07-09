"""Domain record for the notes plugin."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, kw_only=True)
class Note:
    """One persisted note, as stored in the ``notes`` table."""

    id: int
    text: str
    created_at: datetime
    updated_at: datetime
