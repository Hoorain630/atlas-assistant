"""Soft glassmorphism theme: palette, gradients, and widget stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QLinearGradient
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

# Soft, calm palette - translucent dark slate glass with an indigo accent.
GLASS_TOP = QColor(38, 41, 56, 210)
GLASS_BOTTOM = QColor(26, 28, 40, 225)
BORDER = QColor(255, 255, 255, 38)
ACCENT = QColor(129, 140, 248)          # periwinkle
ACCENT_SOFT = QColor(167, 139, 250)     # lilac
TEXT = QColor(233, 235, 243)
SUBTEXT = QColor(158, 164, 184)
USER_BUBBLE = QColor(129, 140, 248, 60)
ASSISTANT_BUBBLE = QColor(255, 255, 255, 20)
SHADOW = QColor(0, 0, 0, 140)

# Room to paint the drop shadow around frameless windows.
SHADOW_MARGIN = 24
RADIUS = 22


def glass_gradient(width: float, height: float) -> QLinearGradient:
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0.0, GLASS_TOP)
    gradient.setColorAt(1.0, GLASS_BOTTOM)
    return gradient


def soft_shadow(widget: QWidget, *, blur: int = 40, dy: int = 8) -> QGraphicsDropShadowEffect:
    """A large, soft drop shadow (the depth cue that sells glassmorphism)."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(SHADOW)
    widget.setGraphicsEffect(effect)
    return effect


def _rgba(color: QColor) -> str:
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"


STYLESHEET = f"""
QWidget {{
    color: {_rgba(TEXT)};
    font-family: 'Segoe UI', 'Inter', sans-serif;
    font-size: 14px;
}}
QLineEdit#composer {{
    background: rgba(255, 255, 255, 18);
    border: 1px solid {_rgba(BORDER)};
    border-radius: 16px;
    padding: 10px 16px;
    selection-background-color: {_rgba(ACCENT)};
}}
QLineEdit#composer:focus {{
    border: 1px solid {_rgba(ACCENT)};
    background: rgba(255, 255, 255, 26);
}}
QPushButton#send {{
    background: {_rgba(ACCENT)};
    border: none;
    border-radius: 16px;
    padding: 10px 18px;
    font-weight: 600;
    color: white;
}}
QPushButton#send:hover {{ background: {_rgba(ACCENT_SOFT)}; }}
QPushButton#iconbtn {{
    background: transparent; border: none; color: {_rgba(SUBTEXT)};
    font-size: 18px; padding: 4px 8px; border-radius: 10px;
}}
QPushButton#iconbtn:hover {{ background: rgba(255,255,255,20); color: {_rgba(TEXT)}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{
    background: transparent; width: 8px; margin: 4px;
}}
QScrollBar::handle:vertical {{
    background: rgba(255,255,255,45); border-radius: 4px; min-height: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QLabel#routebadge {{
    color: {_rgba(SUBTEXT)}; font-size: 12px;
}}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent; color: {_rgba(SUBTEXT)};
    padding: 8px 14px; margin-right: 2px; border-radius: 10px;
}}
QTabBar::tab:selected {{ background: rgba(255,255,255,22); color: {_rgba(TEXT)}; }}
QTabBar::tab:hover:!selected {{ color: {_rgba(TEXT)}; }}
QComboBox {{
    background: rgba(255,255,255,18); border: 1px solid {_rgba(BORDER)};
    border-radius: 10px; padding: 6px 10px;
}}
QComboBox:focus {{ border: 1px solid {_rgba(ACCENT)}; }}
QComboBox QAbstractItemView {{
    background: {_rgba(GLASS_BOTTOM)}; border: 1px solid {_rgba(BORDER)};
    selection-background-color: {_rgba(ACCENT)};
}}
QTableWidget, QListWidget, QTextEdit {{
    background: rgba(255,255,255,10); border: 1px solid {_rgba(BORDER)};
    border-radius: 12px; padding: 4px;
}}
QTableWidget {{ gridline-color: rgba(255,255,255,16); }}
QHeaderView::section {{
    background: transparent; color: {_rgba(SUBTEXT)}; border: none;
    padding: 6px; font-weight: 600;
}}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: {_rgba(USER_BUBBLE)};
}}
QTextEdit#logview {{
    font-family: 'Cascadia Code', 'Consolas', monospace; font-size: 12px;
}}
QLabel#statvalue {{ font-size: 22px; font-weight: 700; color: {_rgba(TEXT)}; }}
QLabel#statlabel {{ font-size: 12px; color: {_rgba(SUBTEXT)}; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#pill {{
    background: rgba(255,255,255,16); border-radius: 9px; padding: 2px 8px;
    color: {_rgba(SUBTEXT)}; font-size: 11px;
}}
"""
