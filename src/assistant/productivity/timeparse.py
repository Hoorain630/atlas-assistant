"""Pure time parsing for calendar/reminders/alarms (local-timezone aware)."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo


def local_tzinfo() -> tzinfo:
    info = datetime.now().astimezone().tzinfo
    assert info is not None
    return info


def parse_datetime(value: str) -> datetime:
    """Parse an ISO datetime; naive values are treated as local time."""
    parsed = datetime.fromisoformat(value.strip())
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=local_tzinfo())


def alarm_datetime(hhmm: str, *, now: datetime) -> datetime:
    """Next occurrence of a HH:MM time at or after *now* (same tz as *now*)."""
    try:
        hour_str, minute_str = hhmm.strip().split(":", 1)
        hour, minute = int(hour_str), int(minute_str)
    except ValueError as exc:
        raise ValueError(f"invalid time {hhmm!r}; use HH:MM") from exc
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"invalid time {hhmm!r}; use HH:MM")
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate
