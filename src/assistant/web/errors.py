"""Web capability error taxonomy."""

from __future__ import annotations

from typing import Literal

from assistant.core.errors import AssistantError

WebErrorKind = Literal[
    "backend_missing",  # a required library isn't installed
    "network",          # request failed / timed out / connection error
    "rate_limited",     # upstream throttled us
    "not_found",        # the query returned nothing / a 404
    "invalid_input",    # caller arguments are wrong
    "backend_error",    # anything else
]


class WebError(AssistantError):
    """A web capability failed, with a categorized reason."""

    def __init__(self, message: str, *, kind: WebErrorKind = "backend_error") -> None:
        super().__init__(message)
        self.kind = kind

    def __str__(self) -> str:
        return f"{super().__str__()} ({self.kind})"
