"""Admin screens populate correctly (offscreen)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from assistant.desktop.admin_data import DashboardStats, PluginInfo, ShortTermRow  # noqa: E402
from assistant.desktop.audit_read import AuditEntry  # noqa: E402
from assistant.models.memory import MemoryItem  # noqa: E402
from assistant.ui.widgets.admin import (  # noqa: E402
    AdminWindow,
    DashboardScreen,
    MemoryScreen,
    PluginsScreen,
    SettingsScreen,
)

_FAKE_DATA = SimpleNamespace(log_dir=None, audit_path=None)


def _memory_item(text: str) -> MemoryItem:
    now = datetime.now(UTC)
    return MemoryItem(
        id="m1",
        text=text,
        kind="fact",
        importance=0.7,
        created_at=now,
        last_accessed_at=now,
        access_count=1,
    )


def test_dashboard_populates_stats(qtbot) -> None:
    screen = DashboardScreen(_FAKE_DATA)
    qtbot.addWidget(screen)
    stats = DashboardStats(
        provider="groq",
        model="llama-3.3",
        long_term_count=12,
        session_count=3,
        plugin_count=15,
        plugins=("file_ops",),
        recent_audit=(
            AuditEntry(
                ts="2026-07-09T10:00:00",
                event="plugin.execute",
                action="shell",
                decision="blocked",
                outcome="blocked",
                confirmed_by="",
                detail="",
            ),
        ),
    )
    screen.populate(stats)
    assert screen._values["provider"].text() == "groq"
    assert screen._values["long"].text() == "12"
    assert "shell" in screen._audit.toPlainText()


def test_plugins_screen_rows_and_checkboxes(qtbot) -> None:
    screen = PluginsScreen(_FAKE_DATA)
    qtbot.addWidget(screen)
    screen.populate(
        [
            PluginInfo("file_ops", ("system.files",), "dangerous", "", True),
            PluginInfo("shell", (), "?", "", False),
        ]
    )
    assert screen._table.rowCount() == 2
    assert screen._table.item(0, 0).text() == "file_ops"
    assert screen._checkbox(0).isChecked() is True
    assert screen._checkbox(1).isChecked() is False


def test_settings_screen_populates(qtbot) -> None:
    screen = SettingsScreen(_FAKE_DATA)
    qtbot.addWidget(screen)
    screen.populate(
        profiles=["default", "dev"],
        active="dev",
        providers={"groq": "llama-3.3", "gemini": "flash"},
        default="groq",
        secret_status={"GROQ_API_KEY": True, "GEMINI_API_KEY": False},
    )
    assert screen._profile.currentText() == "dev"
    assert screen._provider.currentText() == "groq"
    assert set(screen._model_edits) == {"groq", "gemini"}
    assert set(screen._key_edits) == {"GROQ_API_KEY", "GEMINI_API_KEY"}


def test_memory_screen_populates_both_tables(qtbot) -> None:
    screen = MemoryScreen(_FAKE_DATA)
    qtbot.addWidget(screen)
    screen.populate_short([ShortTermRow("Session A", 1, "user", "hello", "msg-1")])
    screen.populate_long([_memory_item("likes tea")])
    assert screen._short.rowCount() == 1
    assert screen._short.item(0, 2).text() == "hello"
    assert screen._long.rowCount() == 1
    assert screen._long.item(0, 1).text() == "likes tea"


def test_admin_window_has_five_tabs(qtbot) -> None:
    window = AdminWindow(_FAKE_DATA)
    qtbot.addWidget(window)
    labels = [window._tabs.tabText(i) for i in range(window._tabs.count())]
    assert labels == ["Dashboard", "Settings", "Plugins", "Memory", "Logs"]
