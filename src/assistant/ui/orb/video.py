"""One looping, muted video layer per orb state (Qt Multimedia).

Wraps a :class:`QMediaPlayer` feeding a :class:`QVideoSink`; the latest frame
is cached as a QImage for the orb widget to composite with crossfade opacity.
Loops infinitely and gaplessly (``QMediaPlayer.Loops.Infinite``) - authoring
the clip as a seamless loop keeps the wrap invisible. Absent files never
construct a player, so the orb falls back to the procedural glow.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink

ORB_STATES = ("idle", "listening", "thinking", "speaking")


def clip_path(assets_dir: Path, state: str) -> Path:
    """The expected clip path for *state* (``assets/orb/{state}.mp4``)."""
    return assets_dir / "orb" / f"{state}.mp4"


def available_clips(assets_dir: Path) -> dict[str, Path]:
    """Existing orb clips keyed by state (empty until the assets are dropped in)."""
    return {
        state: clip_path(assets_dir, state)
        for state in ORB_STATES
        if clip_path(assets_dir, state).is_file()
    }


class OrbVideoLayer:
    """A muted, infinitely-looping clip whose newest frame is exposed as QImage."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._image: QImage | None = None
        self._sink = QVideoSink()
        self._audio = QAudioOutput()
        self._audio.setMuted(True)  # the orb is silent; only the ring hears audio
        self._player = QMediaPlayer()
        self._player.setVideoSink(self._sink)
        self._player.setAudioOutput(self._audio)
        self._player.setLoops(QMediaPlayer.Loops.Infinite)
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._sink.videoFrameChanged.connect(self._on_frame)

    def start(self) -> None:
        self._player.play()

    def stop(self) -> None:
        self._player.stop()

    @property
    def image(self) -> QImage | None:
        return self._image

    @property
    def has_frame(self) -> bool:
        return self._image is not None and not self._image.isNull()

    def _on_frame(self, frame: QVideoFrame) -> None:
        if frame.isValid():
            image = frame.toImage()
            if not image.isNull():
                self._image = image
