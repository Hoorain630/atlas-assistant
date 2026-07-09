"""Productivity data models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Priority = Literal["low", "normal", "high"]
ScheduleKind = Literal["reminder", "alarm"]
Recurrence = Literal["none", "daily"]


@dataclass(frozen=True)
class CalendarEvent:
    id: int
    title: str
    start_at: datetime
    end_at: datetime | None
    location: str
    notes: str
    created_at: datetime


@dataclass(frozen=True)
class Todo:
    id: int
    text: str
    done: bool
    priority: Priority
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ScheduledEvent:
    id: int
    kind: ScheduleKind
    label: str
    due_at: datetime
    recur: Recurrence
    fired: bool
    created_at: datetime


@dataclass(frozen=True)
class ClipEntry:
    id: int
    content: str
    created_at: datetime
