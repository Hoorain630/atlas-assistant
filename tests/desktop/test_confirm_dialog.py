"""GUI confirmation: dialog decisions + QtConfirmer through the real registry.

Security-critical proofs for the desktop approval path: Allow executes, Deny
blocks, Esc/close deny, an unanswered dialog times out to denial (fail-closed),
and teardown is clean either way.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

pytest.importorskip("PySide6")

from assistant.core.bus import EventBus  # noqa: E402
from assistant.llm.types import ToolCall  # noqa: E402
from assistant.plugins.api import PluginMetadata  # noqa: E402
from assistant.plugins.registry import PluginRegistry  # noqa: E402
from assistant.security.confirm import ConfirmationRequest  # noqa: E402
from assistant.ui import theme  # noqa: E402
from assistant.ui.widgets.confirm_dialog import ConfirmDialog, QtConfirmer  # noqa: E402

REQUEST = ConfirmationRequest(
    action="file_ops", risk="dangerous", call_id="c1",
    params_preview='{"action": "delete", "path": "C:/tmp/x"}',
)


@pytest.fixture(autouse=True)
def _light() -> None:
    theme.set_theme("light")


@pytest.fixture
async def bus() -> Any:
    event_bus = EventBus()
    yield event_bus
    await event_bus.aclose()


class DangerousPlugin:
    metadata = PluginMetadata(
        name="danger", description="test plugin", permissions=(), risk="dangerous"
    )
    parameters: Mapping[str, Any] = {"type": "object", "properties": {}}

    def __init__(self) -> None:
        self.ran = 0

    async def execute(self, arguments: Mapping[str, Any]) -> str:
        self.ran += 1
        return "boom executed"


# -- the dialog itself --------------------------------------------------------


def test_dialog_emits_decision_once(qtbot) -> None:
    dialog = ConfirmDialog(REQUEST)
    qtbot.addWidget(dialog)
    votes: list[bool] = []
    dialog.decided.connect(votes.append)
    dialog.allow_button.click()
    dialog.deny_button.click()   # after deciding, further clicks are ignored
    assert votes == [True]


def test_dialog_deny_and_escape(qtbot) -> None:
    denied = ConfirmDialog(REQUEST)
    qtbot.addWidget(denied)
    votes: list[bool] = []
    denied.decided.connect(votes.append)
    denied.deny_button.click()
    assert votes == [False]

    class _Esc:
        def key(self) -> int:
            from PySide6.QtCore import Qt

            return Qt.Key.Key_Escape

    escaped = ConfirmDialog(REQUEST)
    qtbot.addWidget(escaped)
    esc_votes: list[bool] = []
    escaped.decided.connect(esc_votes.append)
    escaped.keyPressEvent(_Esc())
    assert esc_votes == [False]


def test_dialog_close_is_denial(qtbot) -> None:
    dialog = ConfirmDialog(REQUEST)
    qtbot.addWidget(dialog)
    votes: list[bool] = []
    dialog.decided.connect(votes.append)
    dialog.close()  # user dismissed without answering -> deny
    assert votes == [False]


def test_dangerous_badge_and_default_deny(qtbot) -> None:
    dialog = ConfirmDialog(REQUEST)
    qtbot.addWidget(dialog)
    assert dialog.allow_button.objectName() == "confirm-allow-danger"
    assert dialog.deny_button.isDefault() is True  # Enter never approves


# -- QtConfirmer resolving the future -----------------------------------------


async def _decide_active(confirmer: QtConfirmer, *, allow: bool) -> None:
    for _ in range(50):  # wait for the dialog to be presented
        if confirmer.active is not None:
            break
        await asyncio.sleep(0.01)
    assert confirmer.active is not None
    (confirmer.active.allow_button if allow else confirmer.active.deny_button).click()


async def test_confirmer_allow_and_deny(qtbot) -> None:
    confirmer = QtConfirmer()

    task = asyncio.ensure_future(confirmer.confirm(REQUEST))
    await _decide_active(confirmer, allow=True)
    assert await task is True
    assert confirmer.active is None  # torn down

    task = asyncio.ensure_future(confirmer.confirm(REQUEST))
    await _decide_active(confirmer, allow=False)
    assert await task is False
    assert confirmer.active is None


async def test_confirmer_cancellation_tears_down(qtbot) -> None:
    """Registry timeout cancels confirm(); the dialog must be cleaned up."""
    confirmer = QtConfirmer()
    task = asyncio.ensure_future(confirmer.confirm(REQUEST))
    for _ in range(50):
        if confirmer.active is not None:
            break
        await asyncio.sleep(0.01)
    assert confirmer.active is not None
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert confirmer.active is None


# -- end to end through the real registry -------------------------------------


async def test_registry_executes_on_gui_approval(qtbot, bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    plugin = DangerousPlugin()
    registry.register(plugin)
    confirmer = QtConfirmer()
    registry.set_confirmer(confirmer)

    execute = asyncio.ensure_future(
        registry.execute(ToolCall(id="t1", name="danger", arguments={}))
    )
    await _decide_active(confirmer, allow=True)
    result = await execute
    assert plugin.ran == 1
    assert "boom executed" in result.content


async def test_registry_blocks_on_gui_denial(qtbot, bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus)
    plugin = DangerousPlugin()
    registry.register(plugin)
    confirmer = QtConfirmer()
    registry.set_confirmer(confirmer)

    execute = asyncio.ensure_future(
        registry.execute(ToolCall(id="t2", name="danger", arguments={}))
    )
    await _decide_active(confirmer, allow=False)
    result = await execute
    assert plugin.ran == 0  # never executed
    assert "not approved" in result.content


async def test_registry_times_out_unanswered_dialog(qtbot, bus: EventBus) -> None:
    registry = PluginRegistry(bus=bus, confirm_timeout_seconds=0.2)
    plugin = DangerousPlugin()
    registry.register(plugin)
    confirmer = QtConfirmer()
    registry.set_confirmer(confirmer)

    result = await registry.execute(ToolCall(id="t3", name="danger", arguments={}))
    assert plugin.ran == 0
    assert "not approved" in result.content  # confirm_timeout -> denial
    assert confirmer.active is None          # dialog torn down after cancellation