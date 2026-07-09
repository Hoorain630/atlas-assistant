"""Productivity domain: calendar, todos, scheduled reminders/alarms, clipboard.

Local-first, persisted in the Phase-3 SQLite database via the repositories in
:mod:`assistant.productivity.store`. The scheduler fires reminders/alarms on
the event bus while the app runs (and re-arms pending ones on startup).
"""
