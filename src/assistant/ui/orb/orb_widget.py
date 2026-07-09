"""The Atlas Core orb widget: crossfaded video loops + glow fallback + live ring.

Reflects the pure :class:`CrossfadeController`: each frame it composites the
outgoing state over the incoming one at the crossfade opacity. A state renders
as its looping video frame when ``assets/orb/{state}.mp4`` exists, otherwise as
a procedural radial-gradient glow. The speaking state adds a ring that reacts
live to TTS amplitude (fed via :meth:`set_amplitude`).
"""

from __future__ import annotations

import math
from pathlib import Path
from time import monotonic

from loguru import logger
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from assistant.ui import theme
from assistant.ui.orb.audio import AmplitudeEnvelope
from assistant.ui.orb.glow import glow_pulse, ring_radii
from assistant.ui.orb.state import CrossfadeController, map_voice_state
from assistant.ui.orb.video import OrbVideoLayer, available_clips

_FPS_MS = 16          # ~60 fps
_REAL_AMP_TTL = 0.3   # seconds a real amplitude sample stays "fresh"
_RING_SEGMENTS = 48


def _assets_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "assets"


def _state_color(state: str) -> QColor:
    return {
        "idle": theme.ACCENT_SOFT,
        "listening": theme.ACCENT,
        "thinking": theme.ACCENT_SOFT,
        "speaking": theme.ACCENT,
    }.get(state, theme.ACCENT)


class OrbWidget(QWidget):
    """State-driven orb; drive it with :meth:`set_voice_state` / :meth:`set_amplitude`."""

    def __init__(
        self, *, diameter: int = 200, assets_dir: Path | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setMinimumSize(diameter, diameter)
        # Transparent so only the orb glow paints - no opaque square behind it.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._controller = CrossfadeController()
        self._envelope = AmplitudeEnvelope()
        self._phase = 0.0
        self._amp_target = 0.0
        self._last_real_amp = 0.0

        self._layers: dict[str, OrbVideoLayer] = {}
        self._load_layers(assets_dir or _assets_dir())

        self._timer = QTimer(self)
        self._timer.setInterval(_FPS_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # -- public API ----------------------------------------------------------

    def set_voice_state(self, voice_state: str) -> None:
        self._controller.transition_to(map_voice_state(voice_state))

    def set_amplitude(self, level: float) -> None:
        """Feed a real TTS amplitude sample (0..1) for the speaking ring."""
        self._amp_target = max(0.0, min(1.0, level))
        self._last_real_amp = monotonic()

    @property
    def state(self) -> str:
        return self._controller.state

    @property
    def uses_video(self) -> bool:
        return bool(self._layers)

    # -- construction --------------------------------------------------------

    def _load_layers(self, assets_dir: Path) -> None:
        for state, path in available_clips(assets_dir).items():
            try:
                layer = OrbVideoLayer(path)
                layer.start()
                self._layers[state] = layer
            except Exception:
                logger.opt(exception=True).warning("Orb clip {} failed to load", path)
        if self._layers:
            logger.debug("Orb video layers: {}", sorted(self._layers))
        else:
            logger.debug("Orb using procedural glow fallback (no clips in {})", assets_dir / "orb")

    # -- animation -----------------------------------------------------------

    def _tick(self) -> None:
        dt = _FPS_MS / 1000.0
        self._phase += dt * 2.4
        self._controller.advance(dt)
        self._envelope.push(self._amplitude_target())
        self.update()

    def _amplitude_target(self) -> float:
        if monotonic() - self._last_real_amp < _REAL_AMP_TTL:
            return self._amp_target  # real TTS amplitude drives the ring
        if self._controller.state == "speaking":
            # No live audio wired here yet: a gentle synthetic pulse keeps the
            # ring alive for demos until set_amplitude() receives real levels.
            return 0.32 + 0.22 * (0.5 + 0.5 * math.sin(self._phase * 5.0))
        return 0.0

    # -- painting ------------------------------------------------------------

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if self.width() <= 0 or self.height() <= 0:
            return  # nothing to paint (avoids invalid-surface draws)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        from_state, to_state, t = self._controller.blend()

        if t >= 1.0:
            self._paint_state(painter, to_state, 1.0)
            speaking = 1.0 if to_state == "speaking" else 0.0
        else:
            self._paint_state(painter, from_state, 1.0 - t)
            self._paint_state(painter, to_state, t)
            speaking = (1.0 - t if from_state == "speaking" else 0.0)
            speaking += t if to_state == "speaking" else 0.0

        if speaking > 0.01:
            self._paint_ring(painter, speaking, self._envelope.level)

    def _circle(self) -> tuple[QPointF, float]:
        side = min(self.width(), self.height())
        center = QPointF(self.width() / 2, self.height() / 2)
        return center, side / 2 * 0.82  # leave room for the glow/ring halo

    def _paint_state(self, painter: QPainter, state: str, opacity: float) -> None:
        layer = self._layers.get(state)
        if layer is not None and layer.has_frame:
            self._paint_video(painter, layer, opacity)
        else:
            self._paint_glow(painter, state, opacity)

    def _paint_video(self, painter: QPainter, layer: OrbVideoLayer, opacity: float) -> None:
        image = layer.image
        if image is None:
            return
        center, radius = self._circle()
        clip = QPainterPath()
        clip.addEllipse(center, radius, radius)
        painter.save()
        painter.setOpacity(opacity)
        painter.setClipPath(clip)
        target = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)
        scaled = image.scaled(
            target.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawImage(target.topLeft(), scaled)
        painter.restore()

    def _paint_glow(self, painter: QPainter, state: str, opacity: float) -> None:
        center, radius = self._circle()
        pulse = glow_pulse(state, self._phase, self._envelope.level)
        color = _state_color(state)
        glow_radius = radius * (0.7 + 0.3 * pulse)

        gradient = QRadialGradient(center, glow_radius)
        core = QColor(color)
        core.setAlphaF(min(1.0, 0.85 * opacity))
        mid = QColor(color)
        mid.setAlphaF(min(1.0, (0.35 + 0.35 * pulse) * opacity))
        edge = QColor(color)
        edge.setAlpha(0)
        gradient.setColorAt(0.0, core)
        gradient.setColorAt(0.55, mid)
        gradient.setColorAt(1.0, edge)

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(center, glow_radius, glow_radius)
        # A brighter inner core sells the "core" read.
        inner = QColor(255, 255, 255)
        inner.setAlphaF(min(1.0, (0.12 + 0.20 * pulse) * opacity))
        painter.setBrush(inner)
        painter.drawEllipse(center, radius * 0.34, radius * 0.34)
        painter.restore()

    def _paint_ring(self, painter: QPainter, opacity: float, level: float) -> None:
        center, radius = self._circle()
        radii = ring_radii(level, _RING_SEGMENTS, self._phase)
        color = QColor(theme.ACCENT)
        painter.save()
        pen = QPen(color)
        pen.setWidthF(max(2.0, radius * 0.03))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        base = radius * 1.02
        extent = radius * 0.22
        for i, value in enumerate(radii):
            angle = (2 * math.pi * i) / _RING_SEGMENTS
            direction = QPointF(math.cos(angle), math.sin(angle))
            inner = center + direction * base
            outer = center + direction * (base + value * extent)
            seg = QColor(color)
            seg.setAlphaF(min(1.0, (0.35 + 0.55 * value) * opacity))
            pen.setColor(seg)
            painter.setPen(pen)
            painter.drawLine(inner, outer)
        painter.restore()

    def closeEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        for layer in self._layers.values():
            layer.stop()
        super().closeEvent(event)  # type: ignore[arg-type]
