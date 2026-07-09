"""Pure time parsing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from assistant.productivity.timeparse import alarm_datetime, parse_datetime


def test_parse_naive_gets_local_tz() -> None:
    parsed = parse_datetime("2026-07-10T15:00")
    assert parsed.tzinfo is not None


def test_parse_aware_is_preserved() -> None:
    parsed = parse_datetime("2026-07-10T15:00:00+00:00")
    assert parsed == datetime(2026, 7, 10, 15, 0, tzinfo=UTC)


def test_alarm_future_today() -> None:
    now = datetime(2026, 7, 10, 8, 0, tzinfo=UTC)
    assert alarm_datetime("09:30", now=now) == datetime(2026, 7, 10, 9, 30, tzinfo=UTC)


def test_alarm_past_rolls_to_tomorrow() -> None:
    now = datetime(2026, 7, 10, 10, 0, tzinfo=UTC)
    assert alarm_datetime("09:30", now=now) == datetime(2026, 7, 11, 9, 30, tzinfo=UTC)


def test_alarm_exact_now_rolls_forward() -> None:
    now = datetime(2026, 7, 10, 9, 30, tzinfo=UTC)
    assert alarm_datetime("09:30", now=now) == now + timedelta(days=1)


@pytest.mark.parametrize("bad", ["9", "25:00", "10:99", "nope"])
def test_alarm_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        alarm_datetime(bad, now=datetime.now(UTC))
