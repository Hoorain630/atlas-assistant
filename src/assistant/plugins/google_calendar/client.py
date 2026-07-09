"""Google Calendar API v3 client: list + create events.

Holds credentials + a refresh token, refreshes the access token transparently,
and maps status codes to :class:`GoogleCalendarError`.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from assistant.plugins.google_calendar.auth import GoogleCredentials, refresh_access_token
from assistant.plugins.google_calendar.errors import GoogleCalendarError

_API = "https://www.googleapis.com/calendar/v3"


@dataclass(frozen=True)
class CalendarEventDTO:
    id: str
    summary: str
    start: datetime
    end: datetime | None
    location: str
    html_link: str


class GoogleCalendarClient:
    def __init__(
        self,
        credentials: GoogleCredentials,
        refresh_token: str,
        *,
        calendar_id: str = "primary",
        timezone: str = "",
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._creds = credentials
        self._refresh_token = refresh_token
        self._calendar_id = calendar_id
        self._timezone = timezone
        self._clock = clock
        self._access_token: str | None = None
        self._expires_at = 0.0

    async def _token(self) -> str:
        if self._access_token is not None and self._clock() < self._expires_at:
            return self._access_token
        token = await refresh_access_token(self._creds, self._refresh_token)
        self._access_token = token.access_token
        self._expires_at = self._clock() + token.expires_in - 30
        return self._access_token

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        httpx = _httpx()
        token = await self._token()
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.request(
                    method, f"{_API}{path}", params=params, json=json,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.HTTPError as exc:
            raise GoogleCalendarError(f"request failed: {exc}", kind="network") from exc

        status = response.status_code
        if status == 401 and retry:
            self._access_token = None
            return await self._request(method, path, params=params, json=json, retry=False)
        if status == 403:
            raise GoogleCalendarError(
                "access denied (HTTP 403) - check the calendar scope/consent: "
                f"{_message(response)}",
                kind="permission_denied",
            )
        if status == 404:
            raise GoogleCalendarError(f"calendar {self._calendar_id!r} not found", kind="not_found")
        if status >= 400:
            raise GoogleCalendarError(
                f"Google Calendar API error (HTTP {status}): {_message(response)}", kind="api_error"
            )
        if status == 204 or not response.content:
            return {}
        return dict(response.json())

    async def list_events(
        self, *, time_min: datetime | None = None, max_results: int = 10
    ) -> list[CalendarEventDTO]:
        pivot = (time_min or datetime.now(UTC)).astimezone(UTC)
        data = await self._request(
            "GET", f"/calendars/{self._calendar_id}/events",
            params={
                "timeMin": pivot.isoformat().replace("+00:00", "Z"),
                "maxResults": max_results,
                "singleEvents": "true",
                "orderBy": "startTime",
            },
        )
        return [_to_event(item) for item in data.get("items", [])]

    async def create_event(
        self, *, summary: str, start: datetime, end: datetime, location: str = ""
    ) -> CalendarEventDTO:
        body: dict[str, Any] = {
            "summary": summary,
            "start": self._time_field(start),
            "end": self._time_field(end),
        }
        if location:
            body["location"] = location
        data = await self._request(
            "POST", f"/calendars/{self._calendar_id}/events", json=body
        )
        return _to_event(data)

    def _time_field(self, when: datetime) -> dict[str, str]:
        field = {"dateTime": when.isoformat()}
        if self._timezone:
            field["timeZone"] = self._timezone
        return field


def _to_event(item: dict[str, Any]) -> CalendarEventDTO:
    return CalendarEventDTO(
        id=str(item.get("id", "")),
        summary=str(item.get("summary", "(no title)")),
        start=_parse_when(item.get("start", {})),
        end=_parse_when(item.get("end", {})) if item.get("end") else None,
        location=str(item.get("location", "")),
        html_link=str(item.get("htmlLink", "")),
    )


def _parse_when(field: dict[str, Any]) -> datetime:
    raw = field.get("dateTime") or field.get("date") or ""
    if not raw:
        return datetime.now(UTC)
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _message(response: Any) -> str:
    try:
        return str(response.json().get("error", {}).get("message", "")) or response.text[:120]
    except Exception:
        return str(response.text)[:120]


def _httpx() -> Any:
    try:
        import httpx
    except ImportError as exc:
        raise GoogleCalendarError(
            "Google Calendar needs httpx (the 'google-calendar' extra)", kind="backend_missing"
        ) from exc
    return httpx
