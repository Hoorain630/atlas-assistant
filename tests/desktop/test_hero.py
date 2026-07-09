"""Home hero composition + the routing-text relocation, under offscreen Qt."""

from __future__ import annotations

from datetime import datetime

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QLabel, QPushButton  # noqa: E402

from assistant.ui import theme  # noqa: E402
from assistant.ui.widgets.atlas_window import AtlasWindow, HomePage  # noqa: E402
from assistant.ui.widgets.chat import ChatView  # noqa: E402
from assistant.ui.widgets.hero import (  # noqa: E402
    ACTIONS,
    ActionShortcuts,
    FocusCard,
    TodayCard,
    greeting_text,
)


@pytest.fixture(autouse=True)
def _light() -> None:
    theme.set_theme("light")


def _texts(widget: object) -> list[str]:
    return [lbl.text() for lbl in widget.findChildren(QLabel)]  # type: ignore[attr-defined]


def test_greeting_is_personalized_and_time_aware() -> None:
    assert greeting_text(datetime(2026, 1, 1, 9, 0), name="Alina") == "Good morning, Alina."
    assert greeting_text(datetime(2026, 1, 1, 14, 0), name="Alina") == "Good afternoon, Alina."
    assert greeting_text(datetime(2026, 1, 1, 20, 0), name="Alina") == "Good evening, Alina."


def test_action_shortcuts_emit_search_prefix(qtbot) -> None:
    shortcuts = ActionShortcuts()
    qtbot.addWidget(shortcuts)
    buttons = [b for b in shortcuts.findChildren(QPushButton) if b.objectName() == "action-btn"]
    assert len(buttons) == len(ACTIONS) == 6
    fired: list[str] = []
    shortcuts.triggered.connect(fired.append)
    buttons[0].click()  # Write
    assert fired == ["Write "]


def test_focus_and_today_cards_show_real_state(qtbot) -> None:
    focus = FocusCard()
    today = TodayCard()
    qtbot.addWidget(focus)
    qtbot.addWidget(today)
    focus.set_status("Focus time · cycle 1/4")
    assert "Focus time · cycle 1/4" in _texts(focus)
    # Empty schedule -> honest empty state, never placeholder events.
    assert any("Nothing scheduled" in t for t in _texts(today))
    today.set_events(["Mon Jul 13 · 09:00   Standup"])
    assert any("Standup" in t for t in _texts(today))
    assert not any("Nothing scheduled" in t for t in _texts(today))


def test_home_reveals_conversation_and_hides_shortcuts(qtbot) -> None:
    home = HomePage()
    qtbot.addWidget(home)
    assert home._conversation.isHidden() is True  # clean hero by default
    assert home._shortcuts.isHidden() is False

    home.add_user("draft a note")
    assert home._conversation.isHidden() is False  # chat gets the stage
    assert home._shortcuts.isHidden() is True

    home._hide_conversation()
    assert home._conversation.isHidden() is True
    assert home._shortcuts.isHidden() is False


def test_home_action_requested_wires_through(qtbot) -> None:
    home = HomePage()
    qtbot.addWidget(home)
    fired: list[str] = []
    home.actionRequested.connect(fired.append)
    home._shortcuts.triggered.emit("Analyze ")
    assert fired == ["Analyze "]


def test_routing_text_is_hidden_from_users_and_logged(qtbot) -> None:
    chat = ChatView(show_composer=False)
    qtbot.addWidget(chat)
    assert chat._route.isHidden() is True             # not shown in normal use
    chat.set_route("execution", "general chit-chat")
    assert chat._route.text() == ""                    # never surfaced to the user

    chat.set_debug_routing(True)                        # opt-in debug
    chat.set_route("research", "needs facts")
    assert chat._route.isHidden() is False
    assert "research" in chat._route.text()


def test_atlas_window_hero_wiring(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)

    # Action shortcut primes the search bar and lands on Home.
    window._on_action("Write ")
    assert window._search.text() == "Write "
    assert window._stack.currentWidget() is window.home

    # Home paints the full-bleed atmosphere; other pages don't.
    window.navigate("calendar")
    assert window._home_active is False
    window.navigate("home")
    assert window._home_active is True

    # Focus status reaches the hero card without raising.
    window.set_focus_status("Break · cycle 2/4")


def test_display_name_is_configurable(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)
    window.set_display_name("Hoor")
    assert window.home._greeting.text().endswith("Hoor.")
    window.set_display_name("  ")  # blank falls back, never empty
    assert window.home._greeting.text().rstrip(".").split()[-1] != ""


def test_command_palette_dispatch(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)
    window._on_command("focus")
    assert window._stack.currentWidget() is window.focus

    was_dark = theme.active().is_dark
    window._on_command("theme")
    assert theme.active().is_dark is not was_dark
    window._on_command("theme")  # restore

    assert window._notifications.isHidden() is True
    window._on_command("notifications")
    assert window._notifications.isHidden() is False


def test_window_delegations(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)
    window.notify("Reminder", "stand up")
    assert window._notifications.count == 1
    window.set_amplitude(0.7)          # forwards to the orb ring without raising
    window.add_assistant("hello")      # reveals the conversation panel
    assert window.home._conversation.isHidden() is False


def test_ask_navigates_home_and_emits(qtbot) -> None:
    window = AtlasWindow(None, None)
    qtbot.addWidget(window)
    window.navigate("apps")
    emitted: list[str] = []
    window.submitted.connect(emitted.append)
    window._ask("what's the weather")
    assert emitted == ["what's the weather"]
    assert window._stack.currentWidget() is window.home


def test_greeting_does_not_overlap_the_side_cards(qtbot) -> None:
    window = AtlasWindow(None, None)
    window.resize(940, 640)
    qtbot.addWidget(window)
    window.show()          # realize geometry (the stacked page needs a real size)
    window.navigate("home")
    try:
        home = window.home
        greeting_right = home._greeting.x() + home._greeting.width()
        assert greeting_right <= home.focus_card.x()  # clear of the floating card
        assert home.orb.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
    finally:
        # Hide before the test returns so pytest-qt's post-test event pump never
        # repaints the orb on the offscreen backend (a headless-only native crash).
        window.hide()
