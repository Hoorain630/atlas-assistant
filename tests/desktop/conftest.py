"""Desktop test setup: force Qt's offscreen platform (headless-safe)."""

from __future__ import annotations

import os

# Must be set before any QApplication is created (pytest-qt does that lazily).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
