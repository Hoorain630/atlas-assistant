"""Google Calendar integration plugin (official Google Calendar API v3).

Discovered by the plugin loader as an integration package via the re-exported
``create_plugin``. Auth is OAuth 2.0 with the refresh token kept in Phase-6
secret storage; the ``sync`` action imports events into the local calendar.
"""

from __future__ import annotations

from assistant.plugins.google_calendar.plugin import create_plugin

__all__ = ["create_plugin"]
