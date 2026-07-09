"""Frameless translucent glass base + native Windows backdrop (Mica/Acrylic).

Paints a soft rounded, gradient-filled panel with a hairline border and a
layered soft shadow. On Windows it also requests a native DWM backdrop -
**Mica** on Windows 11 22H2+, **Acrylic** on Windows 10 1803+ / earlier
Windows 11 - and silently falls back to the painted semi-transparent panel
where neither is available. The backdrop is tinted to match the active theme.

Subclasses add content to :attr:`content_layout` (already inset for the
shadow). The bubble overrides ``paintEvent`` to draw a circle.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from assistant.ui import theme

_SHADOW_LAYERS = 10


class GlassWindow(QWidget):
    """A frameless, translucent, rounded glass panel with a native backdrop."""

    def __init__(
        self, *, radius: int = theme.RADIUS, on_top: bool = True, tool: bool = True
    ) -> None:
        super().__init__()
        self._radius = radius
        flags = Qt.WindowType.FramelessWindowHint
        flags |= Qt.WindowType.Tool if tool else Qt.WindowType.Window
        if on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.backdrop = "solid"

        self.content_layout = QVBoxLayout(self)
        margin = theme.SHADOW_MARGIN + 10
        self.content_layout.setContentsMargins(margin, margin, margin, margin)

    def _content_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(
            theme.SHADOW_MARGIN, theme.SHADOW_MARGIN, -theme.SHADOW_MARGIN, -theme.SHADOW_MARGIN
        )

    def showEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)  # type: ignore[arg-type]
        self.backdrop = apply_backdrop(self, theme.active())

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = self._content_rect()

        for i in range(_SHADOW_LAYERS, 0, -1):
            spread = i * 1.6
            layer = rect.adjusted(-spread, -spread + 4, spread, spread + 6)
            path = QPainterPath()
            path.addRoundedRect(layer, self._radius + spread, self._radius + spread)
            painter.fillPath(path, QColor(theme.SHADOW.red(), theme.SHADOW.green(),
                                          theme.SHADOW.blue(), 5))

        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, theme.glass_gradient(rect.width(), rect.height()))
        pen = QPen(theme.BORDER)
        pen.setWidthF(1.2)
        painter.setPen(pen)
        painter.drawPath(path)


def _windows_build() -> int:
    try:
        return int(sys.getwindowsversion().build)
    except Exception:
        return 0


def backdrop_mode(build: int | None = None) -> str:
    """Best backdrop for this OS: 'mica' | 'acrylic' | 'solid'. Pure/testable."""
    if not sys.platform.startswith("win"):
        return "solid"
    build = _windows_build() if build is None else build
    if build >= 22621:   # Windows 11 22H2+: DWM system backdrop (Mica)
        return "mica"
    if build >= 17134:   # Windows 10 1803+ / Windows 11: acrylic blur-behind
        return "acrylic"
    return "solid"


def apply_backdrop(widget: QWidget, palette: theme.Palette) -> str:
    """Request the best native backdrop for *widget*; returns the mode used."""
    mode = backdrop_mode()
    if mode == "mica" and _apply_mica(widget, palette):
        return "mica"
    if mode in ("mica", "acrylic") and _apply_acrylic(widget, palette):
        return "acrylic"
    return "solid"  # painted translucent panel already provides the fallback


def _apply_mica(widget: QWidget, palette: theme.Palette) -> bool:
    """Windows 11 DWM system backdrop (Mica) + dark-mode flag. Best-effort."""
    try:
        import ctypes

        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1 if palette.is_dark else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))  # dark mode
        backdrop = ctypes.c_int(2)  # DWMSBT_MAINWINDOW (Mica)
        dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        return True
    except Exception:
        return False


def _apply_acrylic(widget: QWidget, palette: theme.Palette) -> bool:
    """Windows 10/11 acrylic blur-behind via SetWindowCompositionAttribute."""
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
        accent.GradientColor = palette.backdrop_tint  # theme-tinted (0xAABBGGRR)
        data = WINCOMPATTRDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.pointer(accent)
        data.SizeOfData = ctypes.sizeof(accent)
        set_attr = ctypes.windll.user32.SetWindowCompositionAttribute
        set_attr.argtypes = [wintypes.HWND, ctypes.POINTER(WINCOMPATTRDATA)]
        set_attr(int(widget.winId()), ctypes.byref(data))
        return True
    except Exception:
        return False


# Backwards-compatible alias for the previous single-mode helper.
def enable_acrylic(widget: QWidget) -> bool:
    return apply_backdrop(widget, theme.active()) != "solid"
