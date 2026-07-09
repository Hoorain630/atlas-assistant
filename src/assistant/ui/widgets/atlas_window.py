"""The Atlas main shell: search bar, sidebar, pages, notifications, palette.

A visual reskin of the Phase-13/14 structure. The top search bar and the
Ctrl+K palette both route text through the agent pipeline (via
:attr:`submitted`); the sidebar switches pages; cards show only real data
(HomeData / AdminData) with a labelled "coming soon" for anything unbacked.
"""

from __future__ import annotations

from collections.abc import Callable

from loguru import logger
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from assistant.desktop.admin_data import AdminData
from assistant.desktop.home_data import HomeData, HomeSnapshot
from assistant.ui import theme
from assistant.ui.orb.orb_widget import OrbWidget
from assistant.ui.widgets import cards, hero
from assistant.ui.widgets.admin import (
    DashboardScreen,
    LogsScreen,
    MemoryScreen,
    PluginsScreen,
    SettingsScreen,
    _schedule,
)
from assistant.ui.widgets.chat import ChatView
from assistant.ui.widgets.command_palette import CommandPalette
from assistant.ui.widgets.glass import GlassWindow
from assistant.ui.widgets.notifications import NotificationCenter
from assistant.ui.widgets.sidebar import Sidebar
from assistant.ui.widgets.titlebar import TitleBar, WindowControls
from assistant.ui.widgets.visualizer import MicIndicator

WINDOW_SIZE = (940, 640)
_CARD_ZONE = 234  # right-edge width reserved for the floating Focus/Today cards


def _clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.deleteLater()


class HomePage(QWidget):
    """The hero Home dashboard: atmospheric background, centered orb, greeting,
    action shortcuts, and floating Focus / Today cards (all real data)."""

    actionRequested = Signal(str)  # search-bar prefix from an action shortcut

    def __init__(self) -> None:
        super().__init__()
        # Reserve the right edge for the floating Focus/Today cards so the hero
        # column (greeting, orb, shortcuts) centers clear of them - no overlap.
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 12, _CARD_ZONE, 16)
        root.setSpacing(8)
        root.addStretch(2)

        self._name = hero.display_name()
        self._greeting = QLabel(hero.greeting_text(name=self._name))
        self._greeting.setObjectName("hero-greeting")
        self._greeting.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        subtitle = QLabel("What shall we create today?")
        subtitle.setObjectName("hero-subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        root.addWidget(self._greeting)
        root.addWidget(subtitle)
        root.addSpacing(6)

        self.orb = OrbWidget(diameter=210)
        root.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(6)

        self._shortcuts = hero.ActionShortcuts()
        self._shortcuts.triggered.connect(self.actionRequested.emit)
        root.addWidget(self._shortcuts, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addStretch(3)

        # Floating over the background (positioned in resizeEvent).
        self.focus_card = hero.FocusCard(parent=self)
        self.today_card = hero.TodayCard(parent=self)
        self.chat = ChatView(show_composer=False)
        self._conversation = hero.ConversationPanel(self.chat, parent=self)
        self._conversation.dismissed.connect(self._hide_conversation)

    def resizeEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)  # type: ignore[arg-type]
        m = 8
        cw = self.focus_card.width()
        x = self.width() - cw - m
        self.focus_card.setGeometry(x, m, cw, 116)
        self.today_card.setGeometry(x, m + 116 + 12, cw, 168)
        pw = max(360, min(600, self.width() - cw - m * 3 - 20))
        ph = 210
        px = max(m, (self.width() - cw - m - pw) // 2)
        self._conversation.setGeometry(px, self.height() - ph - m, pw, ph)

    # -- state ---------------------------------------------------------------

    def refresh_greeting(self) -> None:
        self._greeting.setText(hero.greeting_text(name=self._name))

    def set_display_name(self, name: str) -> None:
        self._name = name.strip() or hero.display_name()
        self.refresh_greeting()

    def set_voice_state(self, state: str) -> None:
        self.orb.set_voice_state(state)

    def set_focus_status(self, text: str) -> None:
        self.focus_card.set_status(text)

    def populate(self, snap: HomeSnapshot) -> None:
        self.today_card.set_events(snap.calendar_lines)

    # -- conversation --------------------------------------------------------

    def add_user(self, text: str) -> None:
        self._show_conversation()
        self.chat.add_user(text)

    def add_assistant(self, text: str) -> None:
        self._show_conversation()
        self.chat.add_assistant(text)

    def set_route(self, agent: str, reason: str) -> None:
        self.chat.set_route(agent, reason)

    def _show_conversation(self) -> None:
        if not self._conversation.isVisible():
            self._conversation.show()
            self._conversation.raise_()
            self._shortcuts.hide()  # give the conversation the stage

    def _hide_conversation(self) -> None:
        self._conversation.hide()
        self._shortcuts.show()


class CalendarPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 0, 4, 4)
        root.setSpacing(10)
        title = QLabel("Calendar")
        title.setObjectName("h1")
        root.addWidget(title)
        note = QLabel("Your local calendar. Connect Google Calendar with "
                      "'assistant gcal-login', then say “sync my calendar”.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)
        self._host = QVBoxLayout()
        root.addLayout(self._host)
        root.addStretch(1)

    def populate(self, lines: list[str]) -> None:
        _clear(self._host)
        self._host.addWidget(cards.list_card("Upcoming events", lines,
                                             empty="No upcoming events."))


class FocusPage(QWidget):
    command = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 0, 4, 4)
        root.setSpacing(12)
        title = QLabel("Focus")
        title.setObjectName("h1")
        root.addWidget(title)
        card = cards.Card("Pomodoro")
        self._status = QLabel("Ready. Start a focus session whenever you like.")
        self._status.setObjectName("muted")
        self._status.setWordWrap(True)
        card.add(self._status)
        buttons = QHBoxLayout()
        start = QPushButton("Start 25 / 5")
        start.setObjectName("send")
        start.clicked.connect(
            lambda: self.command.emit("Start a 25 minute Pomodoro with 5 minute breaks")
        )
        stop = QPushButton("Stop")
        stop.setObjectName("iconbtn")
        stop.clicked.connect(lambda: self.command.emit("Stop the Pomodoro"))
        buttons.addWidget(start)
        buttons.addWidget(stop)
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        card.add(holder)
        root.addWidget(card)
        root.addStretch(1)

    def set_status(self, text: str) -> None:
        self._status.setText(text)


class AppsPage(QWidget):
    command = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 0, 4, 4)
        root.setSpacing(12)
        title = QLabel("Apps")
        title.setObjectName("h1")
        root.addWidget(title)
        card = cards.Card("Open an app")
        row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setObjectName("composer")
        self._input.setPlaceholderText("App name, e.g. notepad")
        self._input.returnPressed.connect(self._launch)
        launch = QPushButton("Open")
        launch.setObjectName("send")
        launch.clicked.connect(self._launch)
        row.addWidget(self._input, 1)
        row.addWidget(launch)
        holder = QWidget()
        holder.setLayout(row)
        card.add(holder)
        root.addWidget(card)
        root.addWidget(cards.coming_soon(
            "Installed-app launcher grid",
            "A grid of your installed apps is on the way. For now, type an app "
            "name above and Atlas will open it via the apps plugin.",
        ), 1)

    def _launch(self) -> None:
        name = self._input.text().strip()
        if name:
            self._input.clear()
            self.command.emit(f"Open {name}")


class SettingsPage(QWidget):
    """Embeds the Phase-14 admin screens as tabs."""

    def __init__(self, data: AdminData) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._logs = LogsScreen(data)
        self._tabs = QTabWidget()
        for name, screen in {
            "Dashboard": DashboardScreen(data),
            "Settings": SettingsScreen(data),
            "Plugins": PluginsScreen(data),
            "Memory": MemoryScreen(data),
            "Logs": self._logs,
        }.items():
            self._tabs.addTab(screen, name)
        self._tabs.currentChanged.connect(self._on_tab)
        root.addWidget(self._tabs)

    def activate(self) -> None:
        self._on_tab(self._tabs.currentIndex())

    def deactivate(self) -> None:
        self._logs.stop()

    def _on_tab(self, index: int) -> None:
        screen = self._tabs.widget(index)
        refresh = getattr(screen, "refresh", None)
        if callable(refresh):
            refresh()
        self._logs.start() if screen is self._logs else self._logs.stop()


class AtlasWindow(GlassWindow):
    """The reskinned main window: search + sidebar + pages + palette + notifs."""

    submitted = Signal(str)
    collapseRequested = Signal()
    themeToggled = Signal(str)

    def __init__(
        self, home_data: HomeData | None = None, admin_data: AdminData | None = None
    ) -> None:
        super().__init__(radius=theme.RADIUS, on_top=False, tool=False)
        self.resize(*WINDOW_SIZE)
        self._home_data = home_data
        self._maximized = False
        self._home_active = True  # Home paints the full-bleed atmosphere

        # --- top bar: search + actions + Windows-style controls ---
        self._titlebar = TitleBar(self)
        self._search = QLineEdit()
        self._search.setObjectName("search")
        self._search.setPlaceholderText("Ask Atlas anything…")
        self._search.returnPressed.connect(self._on_search)
        self._mic = MicIndicator()
        theme_btn = self._icon_button("◐", "Toggle light / dark theme", self.toggle_theme)
        bell = self._icon_button("◔", "Notifications", self._toggle_notifications)
        controls = WindowControls()
        controls.minimizeRequested.connect(self.showMinimized)
        controls.maximizeRequested.connect(self._toggle_maximize)
        controls.closeRequested.connect(self.collapseRequested.emit)
        for widget in (self._search, self._mic, theme_btn, bell, controls):
            self._titlebar.row.addWidget(widget)
        self._titlebar.row.setStretch(0, 1)
        self.content_layout.addWidget(self._titlebar)

        # --- body: sidebar + page stack ---
        body = QHBoxLayout()
        body.setSpacing(12)
        self._sidebar = Sidebar()
        self._sidebar.navigate.connect(self.navigate)
        body.addWidget(self._sidebar)

        self._stack = QStackedWidget()
        self.home = HomePage()
        self.calendar = CalendarPage()
        self.focus = FocusPage()
        self.apps = AppsPage()
        self.settings = SettingsPage(admin_data) if admin_data is not None else None
        self._pages: dict[str, QWidget] = {
            "home": self.home, "focus": self.focus,
            "calendar": self.calendar, "apps": self.apps,
        }
        if self.settings is not None:
            self._pages["settings"] = self.settings
        for page in self._pages.values():
            self._stack.addWidget(page)
        body.addWidget(self._stack, 1)
        self.content_layout.addLayout(body, 1)

        self.focus.command.connect(self.submitted.emit)
        self.apps.command.connect(self.submitted.emit)
        self.home.actionRequested.connect(self._on_action)

        # --- overlays ---
        self._notifications = NotificationCenter(parent=self)
        self._palette = CommandPalette(self._palette_commands(), parent=self)
        self._palette.chosen.connect(self._on_command)
        self._palette.asked.connect(self._ask)

    # -- construction helpers ------------------------------------------------

    def _icon_button(self, glyph: str, tip: str, slot: Callable[[], None]) -> QPushButton:
        button = QPushButton(glyph)
        button.setObjectName("iconbtn")
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _palette_commands(self) -> list[tuple[str, str]]:
        commands = [
            ("Go to Home", "home"),
            ("Go to Focus", "focus"),
            ("Go to Calendar", "calendar"),
            ("Go to Apps", "apps"),
            ("Toggle light / dark theme", "theme"),
            ("Show notifications", "notifications"),
        ]
        if self.settings is not None:
            commands.insert(4, ("Open Settings", "settings"))
        return commands

    # -- navigation + actions ------------------------------------------------

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)  # shadow + frosted panel + border
        if not self._home_active:
            return
        # Overlay the full-bleed atmosphere within the rounded content rect, so
        # it sits behind the sidebar and content alike (no white seam).
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self._content_rect()
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.setClipPath(path)
        hero.paint_atmosphere(painter, rect)

    def navigate(self, key: str) -> None:
        page = self._pages.get(key)
        if page is None:
            return
        if self.settings is not None and key != "settings":
            self.settings.deactivate()
        self._home_active = key == "home"
        self.update()  # repaint the base (atmosphere on Home, frosted elsewhere)
        self._sidebar.select(key)
        self._stack.setCurrentWidget(page)
        if key == "home":
            self.home.refresh_greeting()
            self.refresh_home()
        elif key == "calendar":
            self.refresh_calendar()
        elif key == "settings" and self.settings is not None:
            self.settings.activate()

    def _on_action(self, prefix: str) -> None:
        """An action shortcut primes the search bar for the real pipeline."""
        self.navigate("home")
        self._search.setText(prefix)
        self._search.setFocus()

    def _on_command(self, key: str) -> None:
        if key == "theme":
            self.toggle_theme()
        elif key == "notifications":
            self._toggle_notifications()
        else:
            self.navigate(key)

    def _on_search(self) -> None:
        text = self._search.text().strip()
        if text:
            self._search.clear()
            self._ask(text)

    def _ask(self, text: str) -> None:
        if not text:
            return
        self.navigate("home")
        self.submitted.emit(text)

    def toggle_theme(self) -> None:
        from PySide6.QtWidgets import QApplication

        palette = theme.toggle_theme()
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet())  # type: ignore[attr-defined]
        self.backdrop = self._reapply_backdrop()
        self._repaint_tree()
        self.themeToggled.emit(palette.name)

    def _reapply_backdrop(self) -> str:
        from assistant.ui.widgets.glass import apply_backdrop

        return apply_backdrop(self, theme.active())

    def _repaint_tree(self) -> None:
        self.update()
        for child in self.findChildren(QWidget):
            child.update()

    def _toggle_notifications(self) -> None:
        self._notifications.toggle()
        self._dock_notifications()

    def _toggle_maximize(self) -> None:
        self._maximized = not self._maximized
        self.showNormal() if not self._maximized else self.showMaximized()

    # -- real-data refresh ---------------------------------------------------

    def refresh_home(self) -> None:
        if self._home_data is not None:
            _schedule(self._load_home())

    def refresh_calendar(self) -> None:
        if self._home_data is not None:
            _schedule(self._load_calendar())

    async def _load_home(self) -> None:
        assert self._home_data is not None
        try:
            # Today's schedule from the real local calendar (fast; no ChromaDB).
            self.home.populate(await self._home_data.snapshot())
        except Exception:
            logger.opt(exception=True).error("Home dashboard failed to load")

    async def _load_calendar(self) -> None:
        assert self._home_data is not None
        self.calendar.populate(await self._home_data.calendar_lines())

    # -- pipeline-facing delegation ------------------------------------------

    def add_user(self, text: str) -> None:
        self.home.add_user(text)

    def add_assistant(self, text: str) -> None:
        self.home.add_assistant(text)

    def set_route(self, agent: str, reason: str) -> None:
        self.home.set_route(agent, reason)

    def set_voice_state(self, state: str) -> None:
        self.home.set_voice_state(state)
        self._mic.set_state(state)

    def set_focus_status(self, text: str) -> None:
        """Route live Pomodoro status to both the Focus page and the hero card."""
        self.focus.set_status(text)
        self.home.set_focus_status(text)

    def set_display_name(self, name: str) -> None:
        """Set the greeting name from the real user config (user.display_name)."""
        self.home.set_display_name(name)

    def set_amplitude(self, level: float) -> None:
        """Feed live TTS amplitude to the orb's speaking ring (0..1)."""
        self.home.orb.set_amplitude(level)

    def notify(self, title: str, body: str = "") -> None:
        self._notifications.add(title, body)

    def focus_search(self) -> None:
        self._search.setFocus()

    # -- overlay geometry + keys ---------------------------------------------

    def _dock_notifications(self) -> None:
        margin = theme.SHADOW_MARGIN + 6
        self._notifications.setFixedHeight(self.height() - margin * 2 - self._titlebar.height())
        self._notifications.move(
            self.width() - self._notifications.width() - margin,
            self._titlebar.height() + margin,
        )

    def resizeEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)  # type: ignore[arg-type]
        if self._notifications.isVisible():
            self._dock_notifications()
        if self._palette.isVisible():
            self._palette._recenter()  # noqa: SLF001 - internal reposition

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        key = getattr(event, "key", lambda: None)()
        mods = getattr(event, "modifiers", lambda: Qt.KeyboardModifier.NoModifier)()
        if key == Qt.Key.Key_K and mods & Qt.KeyboardModifier.ControlModifier:
            self._palette.open()
            return
        if key == Qt.Key.Key_Escape:
            if self._palette.isVisible():
                self._palette.hide()
            elif self._notifications.isVisible():
                self._notifications.hide()
            else:
                self.collapseRequested.emit()
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]
