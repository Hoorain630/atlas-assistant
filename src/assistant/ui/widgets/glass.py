"""Frameless translucent glass window base + optional Windows acrylic blur.

Paints a soft rounded, gradient-filled panel with a hairline border and a
layered soft shadow (the depth cue that sells glassmorphism). On Windows it
also tries real acrylic blur-behind via DWM, silently no-op elsewhere.

Subclasses add content to :attr:`content_layout` (already inset to leave room
for the shadow). The bubble overrides ``paintEvent`` to draw a circle.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from assistant.ui import theme

_SHADOW_LAYERS = 10


class GlassWindow(QWidget):
    """A frameless, translucent, always-on-top rounded glass panel."""

    def __init__(self, *, radius: int = theme.RADIUS, on_top: bool = True) -> None:
        super().__init__()
        self._radius = radius
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.content_layout = QVBoxLayout(self)
        margin = theme.SHADOW_MARGIN + 10
        self.content_layout.setContentsMargins(margin, margin, margin, margin)

    def _content_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(
            theme.SHADOW_MARGIN, theme.SHADOW_MARGIN, -theme.SHADOW_MARGIN, -theme.SHADOW_MARGIN
        )

    def showEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)  # type: ignore[arg-type]
        enable_acrylic(self)

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = self._content_rect()

        # Soft layered shadow, offset slightly downward.
        for i in range(_SHADOW_LAYERS, 0, -1):
            spread = i * 1.6
            layer = rect.adjusted(-spread, -spread + 4, spread, spread + 6)
            path = QPainterPath()
            path.addRoundedRect(layer, self._radius + spread, self._radius + spread)
            painter.fillPath(path, QColor(0, 0, 0, 5))

        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, theme.glass_gradient(rect.width(), rect.height()))
        pen = QPen(theme.BORDER)
        pen.setWidthF(1.2)
        painter.setPen(pen)
        painter.drawPath(path)


def enable_acrylic(widget: QWidget) -> bool:
    """Enable Windows 10/11 acrylic blur-behind for *widget*. Best-effort."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class ACCENTPOLICY(ctypes.Structure):
            _fields_ = [
                ("AccentState", ctypes.c_int),
                ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint),
                ("AnimationId", ctypes.c_int),
            ]

        class WINCOMPATTRDATA(ctypes.Structure):
            _fields_ = [
                ("Attribute", ctypes.c_int),
                ("Data", ctypes.POINTER(ACCENTPOLICY)),
                ("SizeOfData", ctypes.c_size_t),
            ]

        accent = ACCENTPOLICY()
        accent.AccentState = 4  # ACCENT_ENABLE_ACRYLICBLURBEHIND
        accent.GradientColor = 0x14141E00  # subtle dark tint (AABBGGRR)
        data = WINCOMPATTRDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.pointer(accent)
        data.SizeOfData = ctypes.sizeof(accent)
        set_attr = ctypes.windll.user32.SetWindowCompositionAttribute
        set_attr.argtypes = [wintypes.HWND, ctypes.POINTER(WINCOMPATTRDATA)]
        set_attr(int(widget.winId()), ctypes.byref(data))
        return True
    except Exception:
        return False  # unsupported build / API missing - fall back to translucency
