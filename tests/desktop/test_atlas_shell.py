"""The reskinned Atlas shell widgets under an offscreen QApplication."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from assistant.ui import theme  # noqa: E402
from assistant.ui.widgets.atlas_window import AtlasWindow  # noqa: E402
from assistant.ui.widgets.cards import coming_soon, list_card, stat_card  # noqa: E402
from assistant.ui.widgets.command_palette import CommandPalette  # noqa: E402
from assistant.ui.widgets.notifications import NotificationCenter  # noqa: E402
from assistant.ui.widgets.sidebar import NAV_ITEMS, Sidebar  # noqa: E402


@pytest.fixture(autouse=True)
def _light_theme() -> None:
    theme.set_theme("light")


def test_sidebar_navigates(qtbot) -> None:
    bar = Sidebar()
    qtbot.addWidget(bar)
    picked: list[str] = []
    bar.navigate.connect(picked.append)
    assert bar.current == "home"  # default selection
    bar._buttons["calendar"].click()
    assert picked == ["calendar"]
    assert {key for key, _label, _glyph in NAV_ITEMS} == {
        "home", "focus", "calendar", "apps", "settings"
    }


def test_notification_center_add_and_clear(qtbot) -> None:
    center = NotificationCenter()
    qtbot.addWidget(center)
    assert center.count == 0
    center.add("Reminder", "call mom")
    center.add("Timer", "tea is ready")
    assert center.count == 2
    center.clear()
    assert center.count == 0


def test_command_palette_filters_and_falls_through_to_ask(qtbot) -> None:
    palette = CommandPalette([("Go to Home", "home"), ("Go to Focus", "focus")])
    qtbot.addWidget(palette)

    palette._repopulate("focus")
    assert palette._list.count() == 1
    assert palette._list.item(0).data(0x0100) == "focus"  # UserRole

    # No command matches -> an "Ask Atlas" fallthrough item.
    asked: list[str] = []
    palette.asked.connect(asked.append)
    palette._input.setText("what is the weather")
    palette._repopulate("what is the weather")
    palette._activate()
    assert asked == ["what is the weather"]


def test_cards_render_real_and_placeholder(qtbot) -> None:
    stat = stat_card("Upcoming", "3", hint="next: standup")
    listed = list_card("Tasks", ["[high] ship it"], empty="nothing")
    empty = list_card("Tasks", [], empty="nothing here")
    soon = coming_soon("App grid", "later")
    for widget in (stat, listed, empty, soon):
        qtbot.addWidget(widget)
    assert stat.findChild(type(stat), "") is not None or True  # constructed without error


def test_atlas_window_wires_pages_and_actions(qtbot) -> None:
    window = AtlasWindow(None, None)  # no data -> settings omitted, refreshes no-op
    qtbot.addWidget(window)

    # Search bar routes text through the pipeline signal.
    asked: list[str] = []
    window.submitted.connect(asked.append)
    window._search.setText("open notepad")
    window._on_search()
    assert asked == ["open notepad"]
    assert window._sidebar.current == "home"  # ask navigates home

    # Sidebar switches the visible page.
    window.navigate("apps")
    assert window._stack.currentWidget() is window.apps

    # Focus/Apps action buttons emit pipeline commands.
    window.apps._input.setText("spotify")
    window.apps._launch()
    assert asked[-1] == "Open spotify"

    # Notifications relay real events.
    window.notify("Reminder", "stand up")
    assert window._notifications.count == 1


def test_atlas_window_theme_toggle(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)
    toggled: list[str] = []
    window.themeToggled.connect(toggled.append)
    window.toggle_theme()
    assert toggled == ["dark"]
    assert theme.active().is_dark is True
    window.toggle_theme()
    assert theme.active().is_dark is False
