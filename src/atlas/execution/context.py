"""Execution context: who/what initiated an action, and how trusted it is."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class ActionSource(StrEnum):
    """The surface an action originated from."""

    VOICE = "voice"
    TEXT = "text"
    UI = "ui"
    API = "api"
    SCHEDULER = "scheduler"
    AGENT = "agent"
    PLUGIN = "plugin"


class TrustLevel(StrEnum):
    """Provenance trust of the content that produced this action (SDS §13.7).

    UNTRUSTED marks actions formed while web pages, file contents, OCR text,
    or plugin output were in the model's context — the policy engine escalates
    sensitive actions from untrusted provenance (prompt-injection defense).
    """

    TRUSTED = "trusted"
    UNTRUSTED = "untrusted"


def _new_id() -> str:
    return uuid4().hex


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ActionContext(BaseModel):
    """Immutable environment an action is evaluated and executed within."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    context_id: str = Field(default_factory=_new_id)
    correlation_id: str = Field(default_factory=_new_id)
    session_id: str | None = Field(
        default=None, description="Conversation/session this action belongs to, if any."
    )
    profile: str = Field(default="default", description="User profile namespace.")
    source: ActionSource = ActionSource.TEXT
    initiated_by: str = Field(
        default="user",
        description="Human-readable initiator: 'user', an agent name, or a routine id.",
    )
    trust: TrustLevel = TrustLevel.TRUSTED
    created_at: datetime = Field(default_factory=_utc_now)
