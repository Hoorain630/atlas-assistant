"""Ordered schema migrations.

The lightweight mechanism: ``MIGRATIONS[i]`` moves the schema from version
``i`` to ``i + 1``; ``PRAGMA user_version`` records the current version.
Append new scripts - **never** edit or reorder shipped ones, or existing
databases will diverge from fresh ones.
"""

from __future__ import annotations

MIGRATIONS: tuple[str, ...] = (
    # 0 -> 1: initial schema - sessions, messages, user profile.
    """
    CREATE TABLE sessions (
        id                   TEXT    PRIMARY KEY,
        title                TEXT    NOT NULL DEFAULT '',
        provider             TEXT    NOT NULL DEFAULT '',
        summary              TEXT    NOT NULL DEFAULT '',
        summary_through_seq  INTEGER NOT NULL DEFAULT 0,
        created_at           TEXT    NOT NULL,
        updated_at           TEXT    NOT NULL
    );

    CREATE TABLE messages (
        seq            INTEGER PRIMARY KEY AUTOINCREMENT,
        id             TEXT    NOT NULL UNIQUE,
        session_id     TEXT    NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        role           TEXT    NOT NULL CHECK (role IN ('system', 'user', 'assistant', 'tool')),
        content        TEXT    NOT NULL,
        tool_calls_json TEXT   NOT NULL DEFAULT '[]',
        tool_call_id   TEXT,
        created_at     TEXT    NOT NULL
    );

    CREATE INDEX idx_messages_session_seq ON messages(session_id, seq);

    CREATE TABLE user_profile (
        key        TEXT PRIMARY KEY,
        value      TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """,
    # 1 -> 2: long-term memory consolidation bookkeeping.
    """
    ALTER TABLE sessions ADD COLUMN consolidated_at TEXT;
    """,
    # 2 -> 3: notes plugin storage.
    """
    CREATE TABLE notes (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        text       TEXT    NOT NULL,
        created_at TEXT    NOT NULL,
        updated_at TEXT    NOT NULL
    );
    """,
    # 3 -> 4: productivity plugins - calendar, todos, scheduled (reminders/
    # alarms), and clipboard history.
    """
    CREATE TABLE calendar_events (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        title      TEXT    NOT NULL,
        start_at   TEXT    NOT NULL,
        end_at     TEXT,
        location   TEXT    NOT NULL DEFAULT '',
        notes      TEXT    NOT NULL DEFAULT '',
        created_at TEXT    NOT NULL
    );
    CREATE INDEX idx_calendar_start ON calendar_events(start_at);

    CREATE TABLE todos (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        text       TEXT    NOT NULL,
        done       INTEGER NOT NULL DEFAULT 0,
        priority   TEXT    NOT NULL DEFAULT 'normal',
        due_at     TEXT,
        created_at TEXT    NOT NULL,
        updated_at TEXT    NOT NULL
    );

    CREATE TABLE scheduled_events (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        kind       TEXT    NOT NULL CHECK (kind IN ('reminder', 'alarm')),
        label      TEXT    NOT NULL,
        due_at     TEXT    NOT NULL,
        recur      TEXT    NOT NULL DEFAULT 'none',
        fired      INTEGER NOT NULL DEFAULT 0,
        created_at TEXT    NOT NULL
    );
    CREATE INDEX idx_scheduled_due ON scheduled_events(due_at);

    CREATE TABLE clipboard_history (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        content    TEXT    NOT NULL,
        created_at TEXT    NOT NULL
    );
    CREATE INDEX idx_clip_created ON clipboard_history(created_at DESC);
    """,
)
