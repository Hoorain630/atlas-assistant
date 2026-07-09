"""Google Calendar plugin: agenda, create, sync-into-local, and error paths."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import assistant.plugins.google_calendar.plugin as plugin_mod
from assistant.core.config import GoogleCalendarSettings
from assistant.database.engine import Database
from assistant.plugins.google_calendar.client import CalendarEventDTO
from assistant.plugins.google_calendar.errors import GoogleCalendarError
from assistant.plugins.google_calendar.plugin import GoogleCalendarPlugin
from assistant.productivity.store import CalendarRepository

SOON = datetime.now(UTC) + timedelta(days=1)


class FakeClient:
    def __init__(self, events: list[CalendarEventDTO] | None = None) -> None:
        self.events = events or []
        self.created: list[str] = []

    async def list_events(self, *, time_min: datetime | None = None, max_results: int = 10):
        return self.events

    async def create_event(self, *, summary, start, end, location=""):
        self.created.append(summary)
        return CalendarEventDTO("new", summary, start, end, location, "https://cal/new")


def _plugin(db: Database, client: object) -> GoogleCalendarPlugin:
    plugin = GoogleCalendarPlugin(GoogleCalendarSettings(), CalendarRepository(db))
    plugin._client = client  # type: ignore[assignment]
    return plugin


async def test_agenda(db: Database) -> None:
    client = FakeClient([CalendarEventDTO("e1", "Standup", SOON, None, "Zoom", "l")])
    out = await _plugin(db, client).execute({"action": "agenda"})
    assert "Standup" in out and "Zoom" in out


async def test_agenda_empty(db: Database) -> None:
    out = await _plugin(db, FakeClient()).execute({"action": "agenda"})
    assert "No upcoming events" in out


async def test_create(db: Database) -> None:
    client = FakeClient()
    out = await _plugin(db, client).execute(
        {"action": "create", "summary": "Lunch", "start": "2030-05-01T12:00"}
    )
    assert out.startswith("Created 'Lunch'")
    assert client.created == ["Lunch"]


async def test_create_requires_summary_and_start(db: Database) -> None:
    plugin = _plugin(db, FakeClient())
    no_summary = await plugin.execute({"action": "create", "start": "2030-05-01T12:00"})
    no_start = await plugin.execute({"action": "create", "summary": "x"})
    assert no_summary.startswith("ERROR:") and no_start.startswith("ERROR:")


async def test_sync_imports_and_dedups(db: Database) -> None:
    events = [
        CalendarEventDTO("e1", "Review", SOON, SOON + timedelta(hours=1), "", "l1"),
        CalendarEventDTO("e2", "1:1", SOON + timedelta(hours=2), None, "", "l2"),
    ]
    plugin = _plugin(db, FakeClient(events))
    first = await plugin.execute({"action": "sync"})
    assert "Synced 2" in first
    # Re-syncing the same events imports nothing new.
    second = await plugin.execute({"action": "sync"})
    assert "Synced 0" in second
    stored = await CalendarRepository(db).upcoming()
    assert {e.title for e in stored} == {"Review", "1:1"}


async def test_not_connected(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_mod, "resolve_api_key", lambda _name: None)
    plugin = GoogleCalendarPlugin(GoogleCalendarSettings(), CalendarRepository(db))
    out = await plugin.execute({"action": "agenda"})
    assert out.startswith("ERROR:") and "not_connected" in out


async def test_error_surfaced(db: Database) -> None:
    class Boom:
        async def list_events(self, **_kw):
            raise GoogleCalendarError("denied", kind="permission_denied")

    out = await _plugin(db, Boom()).execute({"action": "agenda"})
    assert out.startswith("ERROR:") and "permission_denied" in out
