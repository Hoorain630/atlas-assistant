"""Spotify integration plugin (official Spotify Web API).

Discovered by the plugin loader as an integration package via the re-exported
``create_plugin``. Playback control needs Spotify Premium + an active device;
auth is OAuth 2.0 with the refresh token kept in Phase-6 secret storage.
"""

from __future__ import annotations

from assistant.plugins.spotify.plugin import create_plugin

__all__ = ["create_plugin"]
