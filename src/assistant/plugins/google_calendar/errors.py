"""Google Calendar error taxonomy."""

from __future__ import annotations

from typing import Literal

from assistant.core.errors import AssistantError

GoogleCalendarErrorKind = Literal[
    "not_connected",      # no credentials / refresh token stored yet
    "permission_denied",  # scope/consent problem (403)
    "not_found",          # calendar or event not found (404)
    "network",            # request failed / timed out
    "backend_missing",    # httpx not installed
    "invalid_input",      # bad arguments
    "api_error",          # anything else from the API
]


class GoogleCalendarError(AssistantError):
    def __init__(self, message: str, *, kind: GoogleCalendarErrorKind = "api_error") -> None:
        super().__init__(message)
        self.kind = kind

    def __str__(self) -> str:
        return f"{super().__str__()} ({self.kind})"
