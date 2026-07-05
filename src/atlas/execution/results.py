"""Action results and status lifecycle."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ActionStatus(StrEnum):
    """Lifecycle states of an action inside the execution pipeline.

    Flow: PENDING -> (AWAITING_CONFIRMATION ->) RUNNING -> SUCCEEDED | FAILED,
    with DENIED, CANCELLED, and TIMED_OUT as the other terminal exits.
    """

    PENDING = "pending"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    DENIED = "denied"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


TERMINAL_STATUSES: frozenset[ActionStatus] = frozenset(
    {
        ActionStatus.DENIED,
        ActionStatus.SUCCEEDED,
        ActionStatus.FAILED,
        ActionStatus.CANCELLED,
        ActionStatus.TIMED_OUT,
    }
)
"""Statuses after which an action's record never changes again."""


class ActionResult(BaseModel):
    """Immutable outcome of one action's trip through the pipeline.

    ``validated`` distinguishes "the executor returned" from "the declared
    postconditions were checked" — Atlas never reports unverified success
    as success (charter G-R5).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    action_id: str
    status: ActionStatus
    output: Mapping[str, Any] = Field(default_factory=dict)
    error: str | None = Field(
        default=None, description="Technical failure summary (user phrasing happens later)."
    )
    validated: bool = Field(
        default=False, description="True only after postcondition validation passed."
    )
    undo_token: str | None = Field(
        default=None, description="Undo-journal reference when the action is reversible."
    )
    started_at: datetime | None = None
    finished_at: datetime | None = None
