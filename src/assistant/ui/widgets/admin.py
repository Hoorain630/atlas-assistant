"""The admin window and its five screens (reusing the Phase-13 glass theme).

Dashboard, Settings, Plugins, Memory, and Logs. Each screen has a sync
``populate(...)`` that fills widgets from already-fetched data (so it's
testable without a loop) and a ``refresh()`` that fetches via
:class:`AdminData` and populates.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from assistant.desktop.admin_data import AdminData, DashboardStats, PluginInfo, ShortTermRow
from assistant.desktop.log_tail import LogTailer, newest_log
from assistant.models.memory import MemoryItem
from assistant.ui.widgets.glass import GlassWindow


def _schedule(coro: Coroutine[Any, Any, None]) -> None:
    """Run an async refresh if a loop is running; no-op otherwise (tests)."""
    try:
        asyncio.ensure_future(coro)
    except RuntimeError:
        coro.close()


def _h2(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("h2")
    return label


def _stat_card(label: str) -> tuple[QWidget, QLabel]:
    card = QWidget()
    card.setStyleSheet("background: rgba(255,255,255,12); border-radius: 14px;")
    box = QVBoxLayout(card)
    box.setContentsMargins(16, 14, 16, 14)
    value = QLabel("-")
    value.setObjectName("statvalue")
    caption = QLabel(label)
    caption.setObjectName("statlabel")
    box.addWidget(value)
    box.addWidget(caption)
    return card, value


def _clear_form(form: QFormLayout) -> None:
    while form.rowCount():
        form.removeRow(0)


def _table(headers: list[str], stretch_col: int) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    return table


# -- Dashboard ---------------------------------------------------------------


class DashboardScreen(QWidget):
    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self._data = data
        root = QVBoxLayout(self)
        grid = QGridLayout()
        root.addLayout(grid)
        self._values: dict[str, QLabel] = {}
        specs = [
            ("LLM provider", "provider"),
            ("Model", "model"),
            ("Long-term memories", "long"),
            ("Sessions", "sessions"),
            ("Active plugins", "plugins"),
        ]
        for i, (label, key) in enumerate(specs):
            card, value = _stat_card(label)
            grid.addWidget(card, i // 3, i % 3)
            self._values[key] = value
        root.addWidget(_h2("Recent audit activity"))
        self._audit = QTextEdit()
        self._audit.setReadOnly(True)
        root.addWidget(self._audit, 1)

    def populate(self, stats: DashboardStats) -> None:
        self._values["provider"].setText(stats.provider)
        self._values["model"].setText(stats.model)
        self._values["long"].setText(str(stats.long_term_count))
        self._values["sessions"].setText(str(stats.session_count))
        self._values["plugins"].setText(str(stats.plugin_count))
        lines = [f"{e.ts[11:19]}  {e.summary}" for e in reversed(stats.recent_audit)]
        self._audit.setPlainText("\n".join(lines) or "(no audit activity yet)")

    def refresh(self) -> None:
        _schedule(self._load())

    async def _load(self) -> None:
        self.populate(await self._data.dashboard())


# -- Settings ----------------------------------------------------------------


class SettingsScreen(QWidget):
    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self._data = data
        root = QVBoxLayout(self)
        form = QFormLayout()
        self._profile = QComboBox()
        self._provider = QComboBox()
        form.addRow("Active profile", self._profile)
        form.addRow("Default LLM provider", self._provider)
        root.addLayout(form)

        root.addWidget(_h2("Provider models"))
        self._models_form = QFormLayout()
        root.addLayout(self._models_form)
        self._model_edits: dict[str, QLineEdit] = {}

        root.addWidget(_h2("API keys (written to encrypted secret storage)"))
        self._keys_form = QFormLayout()
        root.addLayout(self._keys_form)
        self._key_edits: dict[str, QLineEdit] = {}

        root.addStretch(1)
        self._status = QLabel("")
        self._status.setObjectName("statlabel")
        save = QPushButton("Save")
        save.setObjectName("send")
        save.clicked.connect(self._save)
        row = QHBoxLayout()
        row.addWidget(self._status, 1)
        row.addWidget(save)
        root.addLayout(row)

    def refresh(self) -> None:
        self.populate(
            self._data.profiles(),
            self._data.active_profile(),
            self._data.providers(),
            self._data.default_provider(),
            self._data.secret_status(),
        )

    def populate(
        self,
        profiles: list[str],
        active: str,
        providers: dict[str, str],
        default: str,
        secret_status: dict[str, bool],
    ) -> None:
        self._profile.clear()
        self._profile.addItems(profiles)
        self._profile.setCurrentText(active)
        self._provider.clear()
        self._provider.addItems(sorted(providers))
        self._provider.setCurrentText(default)

        _clear_form(self._models_form)
        self._model_edits = {}
        for name, model in sorted(providers.items()):
            edit = QLineEdit(model)
            self._model_edits[name] = edit
            self._models_form.addRow(name, edit)

        _clear_form(self._keys_form)
        self._key_edits = {}
        for key, present in secret_status.items():
            edit = QLineEdit()
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.setPlaceholderText(
                "set (enter to replace)" if present else "not set - enter to add"
            )
            self._key_edits[key] = edit
            self._keys_form.addRow(key, edit)

    def _save(self) -> None:
        try:
            self._data.apply_config(
                active_profile=self._profile.currentText(),
                default_provider=self._provider.currentText(),
                provider_models={
                    name: edit.text().strip()
                    for name, edit in self._model_edits.items()
                    if edit.text().strip()
                },
            )
            stored = 0
            for key, edit in self._key_edits.items():
                if edit.text().strip():
                    self._data.set_secret(key, edit.text().strip())
                    edit.clear()
                    stored += 1
            self._status.setText(
                f"Saved. {stored} key(s) stored. Config changes take effect on restart."
            )
        except Exception as exc:  # noqa: BLE001 - surface any save error in the UI
            self._status.setText(f"Error: {exc}")


# -- Plugins -----------------------------------------------------------------


class PluginsScreen(QWidget):
    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self._data = data
        self._infos: list[PluginInfo] = []
        root = QVBoxLayout(self)
        self._table = _table(["Plugin", "Risk", "Permissions", "Enabled"], stretch_col=2)
        root.addWidget(self._table, 1)
        self._note = QLabel("Enable/disable is saved to config and applies on restart.")
        self._note.setObjectName("statlabel")
        root.addWidget(self._note)

    def refresh(self) -> None:
        self.populate(self._data.plugins())

    def populate(self, infos: list[PluginInfo]) -> None:
        self._infos = infos
        self._table.setRowCount(len(infos))
        for row, info in enumerate(infos):
            self._table.setItem(row, 0, QTableWidgetItem(info.name))
            self._table.setItem(row, 1, QTableWidgetItem(info.risk))
            self._table.setItem(row, 2, QTableWidgetItem(", ".join(info.permissions) or "-"))
            check = QCheckBox()
            check.setChecked(info.enabled)
            check.toggled.connect(self._on_toggle)
            self._table.setCellWidget(row, 3, check)

    def _on_toggle(self) -> None:
        disabled = [
            self._infos[row].name
            for row in range(len(self._infos))
            if not self._checkbox(row).isChecked()
        ]
        self._data.set_plugins_disabled(disabled)
        self._note.setText(f"Saved. {len(disabled)} disabled. Applies on restart.")

    def _checkbox(self, row: int) -> QCheckBox:
        return self._table.cellWidget(row, 3)  # type: ignore[return-value]


# -- Memory ------------------------------------------------------------------


class MemoryScreen(QWidget):
    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self._data = data
        root = QVBoxLayout(self)
        self._search = QLineEdit()
        self._search.setObjectName("composer")
        self._search.setPlaceholderText("Search memories...")
        self._search.returnPressed.connect(self.refresh)
        root.addWidget(self._search)

        self._tabs = QTabWidget()
        self._short = _table(["Session", "Role", "Content", ""], stretch_col=2)
        self._long = _table(["Kind", "Memory", ""], stretch_col=1)
        self._tabs.addTab(self._short, "Short-term")
        self._tabs.addTab(self._long, "Long-term")
        root.addWidget(self._tabs, 1)

    def refresh(self) -> None:
        _schedule(self._load())

    async def _load(self) -> None:
        query = self._search.text()
        self.populate_short(await self._data.short_term(query))
        self.populate_long(await self._data.long_term(query))

    def populate_short(self, rows: list[ShortTermRow]) -> None:
        self._short.setRowCount(len(rows))
        for r, item in enumerate(rows):
            self._short.setItem(r, 0, QTableWidgetItem(item.session_title))
            self._short.setItem(r, 1, QTableWidgetItem(item.role))
            self._short.setItem(r, 2, QTableWidgetItem(item.content[:400]))
            button = self._delete_button(lambda mid=item.message_id: self._del_short(mid))
            self._short.setCellWidget(r, 3, button)

    def populate_long(self, items: list[MemoryItem]) -> None:
        self._long.setRowCount(len(items))
        for r, item in enumerate(items):
            self._long.setItem(r, 0, QTableWidgetItem(item.kind))
            self._long.setItem(r, 1, QTableWidgetItem(item.text))
            button = self._delete_button(lambda mid=item.id: self._del_long(mid))
            self._long.setCellWidget(r, 2, button)

    def _delete_button(self, on_click: Any) -> QPushButton:
        button = QPushButton("Delete")
        button.setObjectName("iconbtn")
        button.clicked.connect(on_click)
        return button

    def _del_short(self, message_id: str) -> None:
        _schedule(self._delete_short(message_id))

    async def _delete_short(self, message_id: str) -> None:
        await self._data.delete_message(message_id)
        await self._load()

    def _del_long(self, item_id: str) -> None:
        _schedule(self._delete_long(item_id))

    async def _delete_long(self, item_id: str) -> None:
        await self._data.delete_long_term(item_id)
        await self._load()


# -- Logs --------------------------------------------------------------------


class LogsScreen(QWidget):
    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self._data = data
        self._tailer: LogTailer | None = None
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self._mode = QComboBox()
        self._mode.addItems(["App log", "Audit log"])
        self._mode.currentIndexChanged.connect(self._switch)
        top.addWidget(QLabel("Source"))
        top.addWidget(self._mode)
        top.addStretch(1)
        root.addLayout(top)
        self._view = QTextEdit()
        self._view.setObjectName("logview")
        self._view.setReadOnly(True)
        root.addWidget(self._view, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        self._switch()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _is_app_log(self) -> bool:
        return self._mode.currentText() == "App log"

    def _switch(self, *_a: object) -> None:
        self._view.clear()
        self._tailer = None
        if self._is_app_log():
            path = newest_log(self._data.log_dir)
            if path is None:
                self._view.setPlainText("(no log file yet)")
                return
            self._tailer = LogTailer(path)
            self._append(self._tailer.start(300))
        else:
            self._render_audit()

    def _poll(self) -> None:
        if self._is_app_log():
            if self._tailer is None:
                self._switch()
                return
            self._append(self._tailer.poll())
        else:
            self._render_audit()

    def _render_audit(self) -> None:
        entries = self._data.recent_audit(200)
        self._view.setPlainText(
            "\n".join(f"{e.ts[:19]}  {e.event}  {e.summary}" for e in entries)
            or "(no audit activity yet)"
        )
        self._scroll_to_end()

    def _append(self, lines: list[str]) -> None:
        for line in lines:
            self._view.append(line)
        if lines:
            self._scroll_to_end()

    def _scroll_to_end(self) -> None:
        bar = self._view.verticalScrollBar()
        bar.setValue(bar.maximum())


# -- Admin window ------------------------------------------------------------


class AdminWindow(GlassWindow):
    """Tabbed admin shell holding the five screens."""

    def __init__(self, data: AdminData) -> None:
        super().__init__()
        self.resize(760, 580)
        header = QHBoxLayout()
        title = QLabel("Atlas - Admin")
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        close = QPushButton("x")
        close.setObjectName("iconbtn")
        close.clicked.connect(self.hide)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        self.content_layout.addLayout(header)

        self._logs = LogsScreen(data)
        self._screens: dict[str, QWidget] = {
            "Dashboard": DashboardScreen(data),
            "Settings": SettingsScreen(data),
            "Plugins": PluginsScreen(data),
            "Memory": MemoryScreen(data),
            "Logs": self._logs,
        }
        self._tabs = QTabWidget()
        for name, screen in self._screens.items():
            self._tabs.addTab(screen, name)
        self._tabs.currentChanged.connect(self._on_tab)
        self.content_layout.addWidget(self._tabs, 1)

    def open(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self._on_tab(self._tabs.currentIndex())

    def _on_tab(self, index: int) -> None:
        screen = self._tabs.widget(index)
        refresh = getattr(screen, "refresh", None)
        if callable(refresh):
            refresh()
        if screen is self._logs:
            self._logs.start()
        else:
            self._logs.stop()

    def hideEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        self._logs.stop()
        super().hideEvent(event)  # type: ignore[arg-type]

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if getattr(event, "key", lambda: None)() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)  # type: ignore[arg-type]
