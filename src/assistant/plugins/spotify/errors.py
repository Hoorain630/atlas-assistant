"""Spotify error taxonomy."""

from __future__ import annotations

from typing import Literal

from assistant.core.errors import AssistantError

SpotifyErrorKind = Literal[
    "not_connected",     # no credentials / refresh token stored yet
    "premium_required",  # playback control needs Spotify Premium
    "no_device",         # no active Spotify device to control
    "not_found",         # search returned nothing
    "network",           # request failed / timed out
    "backend_missing",   # httpx not installed
    "api_error",         # anything else from the API
]


class SpotifyError(AssistantError):
    def __init__(self, message: str, *, kind: SpotifyErrorKind = "api_error") -> None:
        super().__init__(message)
        self.kind = kind

    def __str__(self) -> str:
        return f"{super().__str__()} ({self.kind})"
