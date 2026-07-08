"""Incremental log tailing for the live logs viewer.

Reads the tail of a file and then only the new lines appended since, so the
viewer can poll cheaply. Tolerant of a missing file (not created yet) and of
rotation (the path can be re-pointed at a newer log).
"""

from __future__ import annotations

from pathlib import Path


def tail_lines(path: Path, limit: int = 200) -> list[str]:
    """The last *limit* lines of *path* (empty if it doesn't exist yet)."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    return lines[-limit:]


class LogTailer:
    """Yields newly appended lines on each :meth:`poll`."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._offset = 0

    @property
    def path(self) -> Path:
        return self._path

    def retarget(self, path: Path) -> None:
        """Point at a different file (e.g. after log rotation)."""
        self._path = path
        self._offset = 0

    def start(self, limit: int = 200) -> list[str]:
        """Seed with the last *limit* lines and move to end-of-file."""
        if not self._path.exists():
            self._offset = 0
            return []
        data = self._path.read_bytes()
        self._offset = len(data)
        return data.decode("utf-8", errors="replace").splitlines()[-limit:]

    def poll(self) -> list[str]:
        """New complete lines appended since the last read."""
        if not self._path.exists():
            return []
        data = self._path.read_bytes()
        if len(data) < self._offset:  # truncated/rotated -> re-read from start
            self._offset = 0
        chunk = data[self._offset :]
        if not chunk:
            return []
        text = chunk.decode("utf-8", errors="replace")
        # Only consume up to the last newline so we never emit a partial line.
        cut = text.rfind("\n")
        if cut == -1:
            return []
        self._offset += len(text[: cut + 1].encode("utf-8"))
        return text[:cut].splitlines()


def newest_log(log_dir: Path) -> Path | None:
    """The most recent ``assistant_*.log`` in *log_dir*, if any."""
    if not log_dir.exists():
        return None
    candidates = sorted(log_dir.glob("assistant_*.log"))
    return candidates[-1] if candidates else None
