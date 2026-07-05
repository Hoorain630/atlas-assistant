"""API layer: local-only surfaces for UI clients (future).

The core runs headless; every UI (tray, dashboard, future mobile bridge)
is a thin client of these APIs. All surfaces bind to localhost with
per-session token auth; business logic never lives here (charter E2).

TODO(later phase): implement; architecture only for now.
"""
