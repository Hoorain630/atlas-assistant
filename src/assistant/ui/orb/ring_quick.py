"""Optional QML/shader speaking ring (QQuickWidget host).

The default orb uses a painter ring (always works). This loads the live QML
shader ring (``assets/orb/OrbRing.qml`` → ``orb_ring.frag.qsb``) for apps that
prefer the GLSL path; it returns ``None`` if QtQuick or the QML file is
unavailable, so callers fall back to the painter ring without crashing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from loguru import logger


def _assets_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "assets"


def ring_qml_path(assets_dir: Path | None = None) -> Path:
    return (assets_dir or _assets_dir()) / "orb" / "OrbRing.qml"


def create_quick_ring(assets_dir: Path | None = None) -> Any | None:
    """Return a QQuickWidget hosting the QML ring, or None if unavailable."""
    qml = ring_qml_path(assets_dir)
    if not qml.is_file():
        return None
    try:
        from PySide6.QtCore import Qt, QUrl
        from PySide6.QtGui import QColor
        from PySide6.QtQuickWidgets import QQuickWidget

        view = QQuickWidget()
        view.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        view.setClearColor(QColor(Qt.GlobalColor.transparent))
        view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        view.setSource(QUrl.fromLocalFile(str(qml)))
        if view.status() == QQuickWidget.Status.Error:
            logger.warning("OrbRing.qml failed to load: {}", view.errors())
            return None
        return view
    except Exception:
        logger.opt(exception=True).debug("QtQuick ring unavailable; using painter ring")
        return None


def set_quick_ring_amplitude(view: Any, level: float) -> None:
    root = getattr(view, "rootObject", lambda: None)()
    if root is not None:
        root.setProperty("amplitude", max(0.0, min(1.0, level)))
