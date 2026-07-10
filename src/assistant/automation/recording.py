"""Stateful screen recording (full screen or a region).

Recording spans time, so unlike the one-shot :mod:`system_ops` calls it
runs on its own capture thread: :meth:`start` opens a video writer and
spawns the loop, :meth:`stop` signals it and returns the file. Backends
(``mss`` for capture, ``opencv-python`` for encoding) are imported lazily
inside :meth:`start`.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from loguru import logger

from assistant.automation.errors import AutomationError

_DEFAULT_FPS = 12.0


class ScreenRecorder:
    """One in-progress recording at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._path: str | None = None
        self._started_at = 0.0
        self._frames = 0
        self._error: BaseException | None = None

    @property
    def recording(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        path: str,
        *,
        region: tuple[int, int, int, int] | None = None,
        fps: float = _DEFAULT_FPS,
    ) -> None:
        """Begin recording to *path* (mp4). Raises if one is already running."""
        with self._lock:
            if self.recording:
                raise AutomationError("a recording is already in progress", kind="invalid_input")
            if fps <= 0:
                raise AutomationError("fps must be positive", kind="invalid_input")

            # Import here so a machine without the backends can still load the app.
            import cv2  # noqa: F401
            import numpy  # noqa: F401 - imported to fail fast with a clear message

            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._stop.clear()
            self._path = path
            self._frames = 0
            self._error = None
            self._started_at = time.monotonic()
            self._thread = threading.Thread(
                target=self._loop,
                args=(path, region, fps),
                name="screen-recorder",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> tuple[str, float, int]:
        """Stop and finalize the recording. Returns ``(path, seconds, frames)``."""
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                raise AutomationError("no recording is in progress", kind="invalid_input")
            self._stop.set()
        thread.join(timeout=15)
        duration = time.monotonic() - self._started_at
        self._thread = None
        if self._error is not None:
            raise AutomationError(f"recording failed: {self._error}")
        assert self._path is not None
        return self._path, duration, self._frames

    def _loop(self, path: str, region: tuple[int, int, int, int] | None, fps: float) -> None:
        import cv2
        import mss
        import numpy as np

        try:
            with mss.mss() as sct:
                monitor: Any = (
                    sct.monitors[1]
                    if region is None
                    else {
                        "left": region[0],
                        "top": region[1],
                        "width": region[2],
                        "height": region[3],
                    }
                )
                width, height = int(monitor["width"]), int(monitor["height"])
                fourcc = cv2.VideoWriter.fourcc(*"mp4v")  # stub-safe alias of VideoWriter_fourcc
                writer = cv2.VideoWriter(path, fourcc, fps, (width, height))
                if not writer.isOpened():
                    raise AutomationError("could not open the video writer", kind="backend_error")
                interval = 1.0 / fps
                try:
                    while not self._stop.is_set():
                        tick = time.monotonic()
                        frame = np.array(sct.grab(monitor))  # BGRA
                        writer.write(cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR))
                        self._frames += 1
                        remaining = interval - (time.monotonic() - tick)
                        if remaining > 0:
                            self._stop.wait(remaining)
                finally:
                    writer.release()
        except BaseException as exc:  # captured; re-raised from stop()
            self._error = exc
            logger.opt(exception=True).warning("Screen recording loop failed")
