"""Google Calendar plugin: agenda, create event, and sync into the local calendar.

The ``sync`` action fulfils the hook left in the local ``calendar`` plugin:
it pulls upcoming Google events into the same :class:`CalendarRepository` the
rest of the app reads, so nothing else needs to know the calendar's source.
Credentials + the OAuth refresh token come from Phase-6 secret storage.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from assistant.core.config import GoogleCalendarSettings
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices
from assistant.plugins.google_calendar.auth import GoogleCredentials
from assistant.plugins.google_calendar.client import CalendarEventDTO, GoogleCalendarClient
from assistant.plugins.google_calendar.errors import GoogleCalendarError
from assistant.productivity.store import CalendarRepository
from assistant.productivity.timeparse import parse_datetime
from assistant.security.secrets import resolve_api_key


class GoogleCalendarPlugin:
    metadata = PluginMetadata(
        name="google_calendar",
        description=(
            "Google Calendar. action='agenda' lists upcoming events; 'create' adds an event "
            "(summary, start ISO datetime, optional end, location); 'sync' imports upcoming "
            "Google events into the local calendar."
        ),
        permissions=("network", "google_calendar"),
        risk="safe",
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["agenda", "create", "sync"]},
            "summary": {"type": "string"},
            "start": {"type": "string", "description": "ISO datetime, e.g. 2026-07-10T15:00."},
            "end": {"type": "string"},
            "location": {"type": "string"},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, settings: GoogleCalendarSettings, calendar_repo: CalendarRepository) -> None:
        self._settings = settings
        self._repo = calendar_repo
        self._client: GoogleCalendarClient | None = None

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        try:
            client = self._get_client()
            action = str(arguments.get("action", ""))
            if action == "agenda":
                return await self._agenda(client)
            if action == "create":
                return await self._create(client, arguments)
            if action == "sync":
                return await self._sync(client)
            return "ERROR: action must be agenda, create, or sync"
        except GoogleCalendarError as exc:
            return f"ERROR: {exc}"

    async def _agenda(self, client: GoogleCalendarClient) -> str:
        events = await client.list_events(max_results=self._settings.max_results)
        if not events:
            return "No upcoming events on your Google Calendar."
        return "Upcoming events:\n" + "\n".join(_format(event) for event in events)

    async def _create(self, client: GoogleCalendarClient, arguments: Mapping[str, Any]) -> str:
        summary = arguments.get("summary")
        start_raw = arguments.get("start")
        if not isinstance(summary, str) or not summary.strip():
            return "ERROR: 'summary' is required for create"
        if not isinstance(start_raw, str) or not start_raw.strip():
            return "ERROR: 'start' (ISO datetime) is required for create"
        try:
            start = parse_datetime(start_raw)
            if arguments.get("end"):
                end = parse_datetime(str(arguments["end"]))
            else:
                end = start + timedelta(hours=1)
        except ValueError as exc:
            return f"ERROR: {exc}"
        event = await client.create_event(
            summary=summary.strip(), start=start, end=end,
            location=str(arguments.get("location", "")),
        )
        return f"Created '{event.summary}' at {event.start.astimezone():%Y-%m-%d %H:%M}."

    async def _sync(self, client: GoogleCalendarClient) -> str:
        events = await client.list_events(max_results=self._settings.max_results)
        if not events:
            return "Nothing to sync - no upcoming Google events."
        window_end = max(event.start for event in events) + timedelta(minutes=1)
        existing = await self._repo.between(datetime.now(UTC) - timedelta(days=1), window_end)
        seen = {(event.title, event.start_at.isoformat()) for event in existing}
        imported = 0
        for event in events:
            if (event.summary, event.start.isoformat()) in seen:
                continue
            await self._repo.add(
                title=event.summary, start_at=event.start, end_at=event.end,
                location=event.location, notes="(synced from Google Calendar)",
            )
            imported += 1
        return f"Synced {imported} new event(s) from Google Calendar into your local calendar."

    def _get_client(self) -> GoogleCalendarClient:
        if self._client is not None:
            return self._client
        client_id = resolve_api_key(self._settings.client_id_env)
        client_secret = resolve_api_key(self._settings.client_secret_env)
        refresh_token = resolve_api_key(self._settings.refresh_token_env)
        if not (client_id and client_secret and refresh_token):
            raise GoogleCalendarError(
                "Google Calendar isn't connected. Store GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET (assistant secrets set ...), then run "
                "'assistant gcal-login'.",
                kind="not_connected",
            )
        self._client = GoogleCalendarClient(
            GoogleCredentials(client_id, client_secret),
            refresh_token,
            calendar_id=self._settings.calendar_id,
            timezone=self._settings.timezone,
        )
        return self._client


def _format(event: CalendarEventDTO) -> str:
    line = f"- {event.start.astimezone():%Y-%m-%d %H:%M} {event.summary}"
    return line + (f" @ {event.location}" if event.location else "")


def create_plugin(services: PluginServices) -> Plugin:
    return GoogleCalendarPlugin(
        services.settings.integrations.google_calendar, CalendarRepository(services.db)
    )
