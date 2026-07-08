"""The PySide6 desktop shell entry point (``assistant desktop``).

Boots the container, wires the agent pipeline to the glass UI over the event
bus, and runs Qt and asyncio together via qasync. The bubble floats always
on top; clicking it grows the chat window; typing routes through the agent
pipeline; the visualizer reflects the assistant's live I/O state.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from assistant.agents.pipeline import build_pipeline
from assistant.core.container import Container
from assistant.desktop.admin_data import AdminData
from assistant.desktop.bridge import UiBridge
from assistant.desktop.view_controller import ViewController
from assistant.ui import theme
from assistant.ui.widgets.admin import AdminWindow
from assistant.ui.widgets.bubble import AssistantBubble
from assistant.ui.widgets.chat_window import ChatWindow


def run_desktop(
    *, profile: str | None = None, debug: bool | None = None, provider: str | None = None
) -> None:
    """Run the desktop shell until the user quits."""
    from typing import cast

    import qasync
    from PySide6.QtWidgets import QApplication

    app = cast(QApplication, QApplication.instance() or QApplication([]))
    app.setQuitOnLastWindowClosed(False)  # frameless tool windows must not quit the app
    app.setStyleSheet(theme.STYLESHEET)

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        loop.run_until_complete(_amain(profile=profile, debug=debug, provider=provider))


async def _amain(*, profile: str | None, debug: bool | None, provider: str | None) -> None:
    container = await Container.create(profile=profile, debug=debug, quiet_console=True)
    # No confirmer is wired in the GUI yet, so confirm/dangerous tool calls
    # fail closed (denied). A GUI approval dialog arrives with the settings phase.
    pipeline = build_pipeline(container, provider=provider)
    pipeline.start()
    bridge = UiBridge(container.bus, pipeline)

    bubble = AssistantBubble()
    window = ChatWindow()
    controller = ViewController(bubble, window)
    admin = AdminWindow(AdminData(container))

    bridge.userMessage.connect(window.add_user)
    bridge.responseReceived.connect(window.add_assistant)
    bridge.routed.connect(window.set_route)
    bridge.voiceStateChanged.connect(window.set_voice_state)
    bridge.voiceStateChanged.connect(bubble.set_state)
    window.submitted.connect(bridge.send)
    window.settingsRequested.connect(admin.open)

    quit_event = asyncio.Event()
    bubble.quitRequested.connect(quit_event.set)

    controller.show_bubble()
    logger.info("Desktop shell ready")
    try:
        await quit_event.wait()
    finally:
        bridge.close()
        pipeline.stop()
        await container.aclose()
