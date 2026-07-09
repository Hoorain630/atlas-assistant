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
from PySide6.QtWidgets import (
    QGridLayout,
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
from assistant.ui.widgets import cards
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


def _clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.deleteLater()


class HomePage(QWidget):
    """Dashboard cards (real data) + a compact conversation transcript."""

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 0, 4, 4)
        root.setSpacing(14)
        greeting = QLabel("Welcome back")
        greeting.setObjectName("h1")
        root.addWidget(greeting)

        self._grid = QGridLayout()
        self._grid.setSpacing(12)
        root.addLayout(self._grid)

        self.chat = ChatView(show_composer=False)
        root.addWidget(self.chat, 1)
        self.orb = OrbWidget(diameter=132)
        root.addWidget(self.orb, 0, Qt.AlignmentFlag.AlignHCenter)
        self._memory_card: cards.Card | None = None

    def set_voice_state(self, state: str) -> None:
        self.orb.set_voice_state(state)

    def populate(self, snap: HomeSnapshot) -> None:
        _clear(self._grid)
        memory = "…" if snap.memory_count is None else str(snap.memory_count)
        stats = [
            ("Upcoming", str(snap.events_upcoming), snap.next_event or "No events scheduled"),
            ("Open tasks", str(snap.open_todos), "on your todo list"),
            ("Memory", memory, "things remembered"),
            ("Plugins", str(snap.plugin_count), "capabilities ready"),
        ]
        built = [cards.stat_card(title, value, hint=hint) for title, value, hint in stats]
        for col, card in enumerate(built):
            self._grid.addWidget(card, 0, col)
        self._memory_card = built[2]  # updated later by set_memory_count
        self._grid.addWidget(cards.list_card("Reminders", snap.reminder_lines,
                                             empty="No reminders set."), 1, 0, 1, 2)
        self._grid.addWidget(cards.list_card("Tasks", snap.todo_lines,
                                             empty="Nothing on your list."), 1, 2, 1, 2)

    def set_memory_count(self, count: int) -> None:
        if self._memory_card is None:
            return
        for label in self._memory_card.findChildren(QLabel):
            if label.objectName() == "cardbig":
                label.setText(str(count))
                return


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

    def navigate(self, key: str) -> None:
        page = self._pages.get(key)
        if page is None:
            return
        if self.settings is not None and key != "settings":
            self.settings.deactivate()
        self._sidebar.select(key)
        self._stack.setCurrentWidget(page)
        if key == "home":
            self.refresh_home()
        elif key == "calendar":
            self.refresh_calendar()
        elif key == "settings" and self.settings is not None:
            self.settings.activate()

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
            # Fast productivity data first so the cards appear immediately...
            self.home.populate(await self._home_data.snapshot())
            # ...then fill in the long-term memory count (a cold ChromaDB open
            # can take a second; it must not hold up the rest of the dashboard).
            self.home.set_memory_count(await self._home_data.memory_count())
        except Exception:
            logger.opt(exception=True).error("Home dashboard failed to load")

    async def _load_calendar(self) -> None:
        assert self._home_data is not None
        self.calendar.populate(await self._home_data.calendar_lines())

    # -- pipeline-facing delegation ------------------------------------------

    def add_user(self, text: str) -> None:
        self.home.chat.add_user(text)

    def add_assistant(self, text: str) -> None:
        self.home.chat.add_assistant(text)

    def set_route(self, agent: str, reason: str) -> None:
        self.home.chat.set_route(agent, reason)

    def set_voice_state(self, state: str) -> None:
        self.home.set_voice_state(state)
        self._mic.set_state(state)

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
