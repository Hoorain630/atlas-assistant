"""Theme palettes, switching, and backdrop-mode detection (no display needed)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from assistant.ui import theme  # noqa: E402
from assistant.ui.widgets.glass import backdrop_mode  # noqa: E402


def test_light_is_the_primary_default() -> None:
    theme.set_theme("light")
    assert theme.active().name == "light"
    assert theme.active().is_dark is False
    # Atlas light identity tokens.
    assert theme.active().base.name().upper() == "#F7F7F8"
    assert theme.active().text.name().upper() == "#0F0F12"
    assert theme.active().accent.name().upper() == "#EBC1C6"
    assert theme.active().border.name().upper() == "#D6D6DA"


def test_toggle_round_trips_and_mirrors_tokens() -> None:
    theme.set_theme("light")
    assert theme.toggle_theme().name == "dark"
    assert theme.DARK.accent == theme.ACCENT  # module tokens follow the switch
    assert theme.toggle_theme().name == "light"
    assert theme.LIGHT.accent == theme.ACCENT


def test_unknown_theme_falls_back_to_light() -> None:
    assert theme.set_theme("neon").name == "light"


def test_stylesheet_reflects_active_palette() -> None:
    light_qss = theme.stylesheet(theme.LIGHT)
    dark_qss = theme.stylesheet(theme.DARK)
    assert theme._rgba(theme.LIGHT.text) in light_qss
    assert light_qss != dark_qss
    assert "font-family" in light_qss and "Inter" in light_qss


def test_state_color_follows_theme() -> None:
    theme.set_theme("light")
    assert theme.state_color("listening") == theme.LIGHT.accent
    theme.set_theme("dark")
    assert theme.state_color("listening") == theme.DARK.accent
    theme.set_theme("light")


@pytest.mark.parametrize(
    ("build", "mode"),
    [(22631, "mica"), (22000, "acrylic"), (19045, "acrylic"), (17134, "acrylic"), (9600, "solid")],
)
def test_backdrop_mode_by_windows_build(build: int, mode: str) -> None:
    import sys

    if not sys.platform.startswith("win"):
        pytest.skip("backdrop modes only apply on Windows")
    assert backdrop_mode(build) == mode
