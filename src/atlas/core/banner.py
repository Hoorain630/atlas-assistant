"""Startup banner shown when the Atlas core runtime comes up."""

from __future__ import annotations

from atlas.config.settings import AtlasSettings
from atlas.models.health import HealthStatus

_ART = r"""
        ___  ______ __     ___    _____
       / _ |/_  __// /    / _ |  / ___/
      / __ | / /  / /__  / __ | _\ \
     /_/ |_|/_/  /____/ /_/ |_|/___/
"""


def render_banner(
    settings: AtlasSettings,
    version: str,
    plugin_count: int,
    overall_health: HealthStatus,
) -> str:
    """Compose the plain-ASCII startup banner (console-encoding safe)."""
    lines = [
        _ART,
        f"  {settings.app.name} v{version}  |  environment: {settings.app.environment}",
        f"  plugins discovered: {plugin_count}  |  health: {overall_health.state.value}"
        f" ({overall_health.detail})",
        "",
        "  Core infrastructure initialized - ready for future modules.",
        "  Voice, AI, memory, and automation arrive in later phases.",
        "  Press Ctrl+C to shut down.",
        "",
    ]
    return "\n".join(lines)
