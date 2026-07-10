"""Atlas visual identity: light-primary / dark-secondary palettes + stylesheet.

A :class:`Palette` holds every colour token; ``LIGHT`` is the new Atlas
identity (frosted white, cream, soft pink, charcoal, rose gold, silver) and
``DARK`` preserves the original glass theme as a toggle-able secondary. The
active palette also mirrors onto module-level tokens (``ACCENT``, ``TEXT``,
``glass_gradient`` ...) that the painted widgets read at paint time, so a
theme switch + repaint restyles everything without touching those widgets.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

# Room to paint the drop shadow around frameless windows.
SHADOW_MARGIN = 24
RADIUS = 20


@dataclass(frozen=True)
class Palette:
    """Every colour the UI draws with, for one theme."""

    name: str
    is_dark: bool
    base: QColor          # window base
    surface: QColor       # cards / secondary surface
    accent_surface: QColor  # selected nav / accent highlight surface
    raised: QColor        # inputs, tables, raised fills
    hover: QColor         # subtle hover overlay
    selected: QColor      # list/table selection
    border: QColor        # hairlines, dividers
    text: QColor
    subtext: QColor
    accent: QColor
    accent_soft: QColor
    on_accent: QColor     # text/icon colour on an accent fill
    glass_top: QColor     # painted panel gradient (behind the acrylic blur)
    glass_bottom: QColor
    shadow: QColor
    user_bubble: QColor
    assistant_bubble: QColor
    danger: QColor
    backdrop_tint: int    # acrylic GradientColor, 0xAABBGGRR


LIGHT = Palette(
    name="light",
    is_dark=False,
    base=QColor(0xF7, 0xF7, 0xF8),
    surface=QColor(0xFA, 0xF4, 0xF2),
    accent_surface=QColor(0xF6, 0xE6, 0xE4),
    raised=QColor(255, 255, 255, 200),
    hover=QColor(15, 15, 18, 14),
    selected=QColor(0xF6, 0xE6, 0xE4),
    border=QColor(0xD6, 0xD6, 0xDA),
    text=QColor(0x0F, 0x0F, 0x12),
    subtext=QColor(0x6B, 0x6B, 0x73),
    accent=QColor(0xEB, 0xC1, 0xC6),
    accent_soft=QColor(0xE3, 0xAC, 0xB3),
    on_accent=QColor(0x0F, 0x0F, 0x12),
    glass_top=QColor(0xF7, 0xF7, 0xF8, 235),
    glass_bottom=QColor(0xFA, 0xF4, 0xF2, 242),
    shadow=QColor(15, 15, 18, 38),
    user_bubble=QColor(0xF6, 0xE6, 0xE4, 255),
    assistant_bubble=QColor(255, 255, 255, 210),
    danger=QColor(0xD9, 0x5A, 0x5A),
    backdrop_tint=0xC0F7F7F7,
)

DARK = Palette(
    name="dark",
    is_dark=True,
    base=QColor(0x1A, 0x1C, 0x28),
    surface=QColor(0x26, 0x29, 0x38),
    accent_surface=QColor(129, 140, 248, 46),
    raised=QColor(255, 255, 255, 18),
    hover=QColor(255, 255, 255, 20),
    selected=QColor(129, 140, 248, 60),
    border=QColor(255, 255, 255, 38),
    text=QColor(233, 235, 243),
    subtext=QColor(158, 164, 184),
    accent=QColor(129, 140, 248),
    accent_soft=QColor(167, 139, 250),
    on_accent=QColor(255, 255, 255),
    glass_top=QColor(38, 41, 56, 210),
    glass_bottom=QColor(26, 28, 40, 225),
    shadow=QColor(0, 0, 0, 140),
    user_bubble=QColor(129, 140, 248, 60),
    assistant_bubble=QColor(255, 255, 255, 20),
    danger=QColor(240, 130, 130),
    backdrop_tint=0x14141E00,
)

_THEMES = {"light": LIGHT, "dark": DARK}
_active: Palette = LIGHT

# Module-level tokens the painted widgets read (kept in sync by _apply()).
GLASS_TOP = LIGHT.glass_top
GLASS_BOTTOM = LIGHT.glass_bottom
BORDER = LIGHT.border
ACCENT = LIGHT.accent
ACCENT_SOFT = LIGHT.accent_soft
TEXT = LIGHT.text
SUBTEXT = LIGHT.subtext
USER_BUBBLE = LIGHT.user_bubble
ASSISTANT_BUBBLE = LIGHT.assistant_bubble
SHADOW = LIGHT.shadow


def active() -> Palette:
    return _active


def set_theme(name: str) -> Palette:
    """Switch the active palette ('light' or 'dark') and mirror its tokens."""
    global _active
    _active = _THEMES.get(name, LIGHT)
    _apply(_active)
    return _active


def toggle_theme() -> Palette:
    return set_theme("dark" if not _active.is_dark else "light")


def _apply(p: Palette) -> None:
    global GLASS_TOP, GLASS_BOTTOM, BORDER, ACCENT, ACCENT_SOFT
    global TEXT, SUBTEXT, USER_BUBBLE, ASSISTANT_BUBBLE, SHADOW
    GLASS_TOP, GLASS_BOTTOM = p.glass_top, p.glass_bottom
    BORDER, ACCENT, ACCENT_SOFT = p.border, p.accent, p.accent_soft
    TEXT, SUBTEXT = p.text, p.subtext
    USER_BUBBLE, ASSISTANT_BUBBLE, SHADOW = p.user_bubble, p.assistant_bubble, p.shadow


def glass_gradient(width: float, height: float) -> QLinearGradient:
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0.0, GLASS_TOP)
    gradient.setColorAt(1.0, GLASS_BOTTOM)
    return gradient


def soft_shadow(widget: QWidget, *, blur: int = 40, dy: int = 8) -> QGraphicsDropShadowEffect:
    """A large, soft drop shadow (the depth cue for the floating panels)."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(SHADOW)
    widget.setGraphicsEffect(effect)
    return effect


def _rgba(color: QColor) -> str:
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"


_FONT_STACK = "'Inter', 'Segoe UI Variable', 'Segoe UI', sans-serif"


def load_fonts() -> None:
    """Register bundled Inter weights if present (assets/fonts/Inter-*.ttf).

    Inter is SIL OFL and safe to ship on any platform. If the TTFs aren't
    bundled we fall back through the font stack to Segoe UI Variable, which
    ships on Windows 11 and reads very close to Inter.
    """
    fonts_dir = Path(__file__).resolve().parents[3] / "assets" / "fonts"
    if not fonts_dir.is_dir():
        return
    for ttf in sorted(fonts_dir.glob("Inter-*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))


def stylesheet(p: Palette | None = None) -> str:
    """Build the global QSS for a palette (defaults to the active one)."""
    p = p or _active
    return f"""
QWidget {{
    color: {_rgba(p.text)};
    font-family: {_FONT_STACK};
    font-size: 14px;
}}
QLabel {{ background: transparent; }}
QLineEdit#composer, QLineEdit#search {{
    background: {_rgba(p.raised)};
    border: 1px solid {_rgba(p.border)};
    border-radius: 14px;
    padding: 9px 14px;
    color: {_rgba(p.text)};
    selection-background-color: {_rgba(p.accent)};
    selection-color: {_rgba(p.on_accent)};
}}
QLineEdit#search {{ border-radius: 18px; padding: 10px 16px; font-size: 15px; }}
QLineEdit#composer:focus, QLineEdit#search:focus {{
    border: 1px solid {_rgba(p.accent)};
}}
QPushButton#send {{
    background: {_rgba(p.accent)}; border: none; border-radius: 14px;
    padding: 9px 18px; font-weight: 600; color: {_rgba(p.on_accent)};
}}
QPushButton#send:hover {{ background: {_rgba(p.accent_soft)}; }}
QPushButton#iconbtn {{
    background: transparent; border: none; color: {_rgba(p.subtext)};
    font-size: 17px; padding: 4px 8px; border-radius: 9px;
}}
QPushButton#iconbtn:hover {{ background: {_rgba(p.hover)}; color: {_rgba(p.text)}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px; }}
QScrollBar::handle:vertical {{
    background: {_rgba(p.border)}; border-radius: 4px; min-height: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QLabel#routebadge {{ color: {_rgba(p.subtext)}; font-size: 12px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent; color: {_rgba(p.subtext)};
    padding: 8px 14px; margin-right: 2px; border-radius: 9px;
}}
QTabBar::tab:selected {{ background: {_rgba(p.accent_surface)}; color: {_rgba(p.text)}; }}
QTabBar::tab:hover:!selected {{ color: {_rgba(p.text)}; }}
QComboBox {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 10px; padding: 6px 10px; color: {_rgba(p.text)};
}}
QComboBox:focus {{ border: 1px solid {_rgba(p.accent)}; }}
QComboBox QAbstractItemView {{
    background: {_rgba(p.surface)}; border: 1px solid {_rgba(p.border)};
    color: {_rgba(p.text)}; selection-background-color: {_rgba(p.accent_surface)};
    selection-color: {_rgba(p.text)};
}}
QTableWidget, QListWidget, QTextEdit {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 12px; padding: 4px; color: {_rgba(p.text)};
}}
QTableWidget {{ gridline-color: {_rgba(p.border)}; }}
QHeaderView::section {{
    background: transparent; color: {_rgba(p.subtext)}; border: none;
    padding: 6px; font-weight: 600;
}}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: {_rgba(p.selected)}; color: {_rgba(p.text)};
}}
QTextEdit#logview {{
    font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px;
}}
QLabel#statvalue {{ font-size: 22px; font-weight: 700; color: {_rgba(p.text)}; }}
QLabel#statlabel {{ font-size: 12px; color: {_rgba(p.subtext)}; }}
QLabel#h1 {{ font-size: 22px; font-weight: 600; color: {_rgba(p.text)}; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#muted {{ color: {_rgba(p.subtext)}; }}
QLabel#pill {{
    background: {_rgba(p.accent_surface)}; border-radius: 9px; padding: 2px 8px;
    color: {_rgba(p.text)}; font-size: 11px;
}}
QLabel#comingsoon {{
    background: {_rgba(p.accent_surface)}; color: {_rgba(p.subtext)};
    border-radius: 8px; padding: 3px 9px; font-size: 11px; font-weight: 600;
}}

/* --- window chrome: Windows-style controls, right-aligned --- */
QPushButton#winmin, QPushButton#winmax, QPushButton#winclose {{
    background: transparent; border: none; color: {_rgba(p.subtext)};
    font-size: 13px; border-radius: 7px;
}}
QPushButton#winmin:hover, QPushButton#winmax:hover {{
    background: {_rgba(p.hover)}; color: {_rgba(p.text)};
}}
QPushButton#winclose:hover {{ background: {_rgba(p.danger)}; color: white; }}

/* --- sidebar navigation --- */
QWidget#sidebar {{ background: transparent; }}
QPushButton#navitem {{
    background: transparent; border: none; color: {_rgba(p.subtext)};
    text-align: left; padding: 9px 14px; border-radius: 11px; font-size: 14px;
}}
QPushButton#navitem:hover {{ background: {_rgba(p.hover)}; color: {_rgba(p.text)}; }}
QPushButton#navitem:checked {{
    background: {_rgba(p.accent_surface)}; color: {_rgba(p.text)}; font-weight: 600;
}}

/* --- cards --- */
#card {{
    background: {_rgba(p.surface)}; border: 1px solid {_rgba(p.border)};
    border-radius: 16px;
}}
QLabel#cardtitle {{ font-size: 13px; font-weight: 600; color: {_rgba(p.subtext)}; }}
QLabel#cardbig {{ font-size: 26px; font-weight: 700; color: {_rgba(p.text)}; }}

/* --- command palette + notification center --- */
QFrame#palette, QFrame#notifpanel {{
    background: {_rgba(p.surface)}; border: 1px solid {_rgba(p.border)};
    border-radius: 16px;
}}
QFrame#notifitem {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 12px;
}}
QLabel#notiftitle {{ font-weight: 600; }}

/* --- Home hero (over the atmospheric background) --- */
QLabel#hero-greeting {{ font-size: 30px; font-weight: 600; color: {_rgba(p.text)}; }}
QLabel#hero-subtitle {{ font-size: 15px; color: {_rgba(p.subtext)}; }}
QFrame#herocard, QFrame#convpanel {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 18px;
}}
QLabel#herocard-title {{
    font-size: 11px; font-weight: 700; color: {_rgba(p.subtext)}; letter-spacing: 1px;
}}
QLabel#herocard-big {{ font-size: 19px; font-weight: 600; color: {_rgba(p.text)}; }}
QPushButton#action-btn {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 16px; font-size: 20px; color: {_rgba(p.text)};
}}
QPushButton#action-btn:hover {{
    background: {_rgba(p.accent_surface)}; border: 1px solid {_rgba(p.accent)};
}}
QLabel#action-label {{ font-size: 11px; color: {_rgba(p.subtext)}; }}

/* --- confirmation dialog --- */
QLabel#confirm-risk {{
    background: {_rgba(p.accent_surface)}; color: {_rgba(p.text)};
    border-radius: 8px; padding: 3px 10px; font-size: 11px; font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#confirm-danger {{
    background: {_rgba(p.danger)}; color: white;
    border-radius: 8px; padding: 3px 10px; font-size: 11px; font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#confirm-params {{
    background: {_rgba(p.raised)}; border: 1px solid {_rgba(p.border)};
    border-radius: 10px; padding: 8px 10px;
    font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px;
}}
QPushButton#confirm-allow-danger {{
    background: transparent; border: 1px solid {_rgba(p.danger)};
    color: {_rgba(p.danger)}; border-radius: 12px; padding: 8px 16px;
}}
QPushButton#confirm-allow-danger:hover {{ background: {_rgba(p.danger)}; color: white; }}
"""


def state_color(state: str) -> QColor:
    """Accent colour for a voice state (read fresh so it follows the theme)."""
    return {
        "idle": SUBTEXT,
        "listening": ACCENT,
        "processing": ACCENT_SOFT,
        "speaking": ACCENT,
        "interrupted": _active.danger,
    }.get(state, SUBTEXT)


_apply(_active)

