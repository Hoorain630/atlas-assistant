"""Google OAuth 2.0 (Authorization Code flow) for the Calendar API.

``access_type=offline`` + ``prompt=consent`` are required to receive a refresh
token. NOTE: while the OAuth consent screen is in "Testing" publishing status
with a sensitive scope like calendar.events, Google expires refresh tokens
after 7 days - publish the app (or re-run login weekly) for durable access.
The refresh token is stored in Phase-6 secret storage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from assistant.plugins.google_calendar.errors import GoogleCalendarError

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
# Least-privilege: read + write calendar events (not full calendar management).
SCOPES = "https://www.googleapis.com/auth/calendar.events"


@dataclass(frozen=True)
class GoogleCredentials:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class TokenResponse:
    access_token: str
    expires_in: int
    refresh_token: str | None = None


def authorize_url(creds: GoogleCredentials, redirect_uri: str, *, state: str = "atlas") -> str:
    query = urlencode(
        {
            "client_id": creds.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "access_type": "offline",  # needed for a refresh token
            "prompt": "consent",       # force a refresh token on re-auth
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


async def _post_token(creds: GoogleCredentials, form: dict[str, str]) -> TokenResponse:
    httpx = _httpx()
    data = {**form, "client_id": creds.client_id, "client_secret": creds.client_secret}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(TOKEN_URL, data=data)
    except httpx.HTTPError as exc:
        raise GoogleCalendarError(f"token request failed: {exc}", kind="network") from exc
    if response.status_code >= 400:
        raise GoogleCalendarError(
            f"token request failed (HTTP {response.status_code}): {response.text[:200]}",
            kind="api_error",
        )
    payload: dict[str, Any] = response.json()
    return TokenResponse(
        access_token=str(payload["access_token"]),
        expires_in=int(payload.get("expires_in", 3600)),
        refresh_token=payload.get("refresh_token"),
    )


async def exchange_code(creds: GoogleCredentials, code: str, redirect_uri: str) -> TokenResponse:
    return await _post_token(
        creds, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    )


async def refresh_access_token(creds: GoogleCredentials, refresh_token: str) -> TokenResponse:
    return await _post_token(
        creds, {"grant_type": "refresh_token", "refresh_token": refresh_token}
    )


def _httpx() -> Any:
    try:
        import httpx
    except ImportError as exc:
        raise GoogleCalendarError(
            "Google Calendar needs httpx (the 'google-calendar' extra)", kind="backend_missing"
        ) from exc
    return httpx
