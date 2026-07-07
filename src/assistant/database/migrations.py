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
)
