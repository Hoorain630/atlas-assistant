"""The PySide6 desktop shell entry point (``assistant desktop``).

Boots the container, wires the agent pipeline to the reskinned Atlas UI over
the event bus, and runs Qt and asyncio together via qasync. A floating bubble
launches the main window; the top search bar and Ctrl+K palette route through
the agent pipeline; the sidebar switches pages; cards show real data only.
"""

from __future__ import annotations

import asyncio
import contextlib

from loguru import logger

from assistant.agents.pipeline import build_pipeline
from assistant.core.container import Container
from assistant.desktop.admin_data import AdminData
from assistant.desktop.bridge import UiBridge
from assistant.desktop.home_data import HomeData
from assistant.desktop.voice_runner import DesktopVoice, start_desktop_voice
from assistant.ui import theme
from assistant.ui.widgets.atlas_window import AtlasWindow
from assistant.ui.widgets.bubble import AssistantBubble
from assistant.ui.widgets.confirm_dialog import QtConfirmer


def run_desktop(
    *, profile: str | None = None, debug: bool | None = None, provider: str | None = None
) -> None:
    """Run the desktop shell until the user quits."""
    from typing import cast

    import qasync
    from PySide6.QtWidgets import QApplication

    app = cast(QApplication, QApplication.instance() or QApplication([]))
    app.setQuitOnLastWindowClosed(False)  # frameless windows must not quit the app
    theme.set_theme("light")  # Atlas light identity is primary
    theme.load_fonts()
    app.setStyleSheet(theme.stylesheet())

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        loop.run_until_complete(_amain(profile=profile, debug=debug, provider=provider))


async def _amain(*, profile: str | None, debug: bool | None, provider: str | None) -> None:
    container = await Container.create(profile=profile, debug=debug, quiet_console=True)
    # Risky (confirm/dangerous) tool calls pause on a GUI approval dialog;
    # timeouts, Esc, or closing the dialog deny (the registry stays fail-closed).
    container.plugins.set_confirmer(QtConfirmer())
    pipeline = build_pipeline(container, provider=provider)
    pipeline.start()
    bridge = UiBridge(container.bus, pipeline)

    window = AtlasWindow(HomeData(container), AdminData(container))
    window.set_display_name(container.settings.user.display_name)  # real config name
    bubble = AssistantBubble()

    bridge.userMessage.connect(window.add_user)
    bridge.responseReceived.connect(window.add_assistant)
    bridge.routed.connect(window.set_route)
    bridge.voiceStateChanged.connect(window.set_voice_state)
    bridge.voiceStateChanged.connect(bubble.set_state)
    bridge.notification.connect(window.notify)
    bridge.pomodoroPhase.connect(window.set_focus_status)
    bridge.ttsLevel.connect(window.set_amplitude)  # live TTS level -> orb ring
    window.submitted.connect(bridge.send)

    def show_window() -> None:
        bubble.hide()
        window.show()
        window.raise_()
        window.activateWindow()
        window.navigate("home")
        window.focus_search()

    def show_bubble() -> None:
        window.hide()
        bubble.show()
        bubble.raise_()

    bubble.clicked.connect(show_window)
    window.collapseRequested.connect(show_bubble)

    quit_event = asyncio.Event()
    bubble.quitRequested.connect(quit_event.set)

    # Hands-free voice starts in the background (wake-word/Whisper model load
    # takes seconds and must not block the UI); text-only if unavailable.
    voice_holder: dict[str, DesktopVoice | None] = {"voice": None}

    async def boot_voice() -> None:
        voice_holder["voice"] = await start_desktop_voice(container, pipeline, bridge)
        if voice_holder["voice"] is not None:
            words = " / ".join(f"“hey {w}”" for w in voice_holder["voice"].wake_words)
            bridge.notification.emit(
                "Voice ready",
                f"Start each request with {words} - e.g. “hey jarvis, what's the weather?”",
            )

    voice_task = asyncio.ensure_future(boot_voice())

    bubble.show()  # start collapsed as a floating launcher
    logger.info("Desktop shell ready (Atlas light theme)")
    try:
        await quit_event.wait()
    finally:
        voice_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await voice_task
        if voice_holder["voice"] is not None:
            await voice_holder["voice"].aclose()
        bridge.close()
        pipeline.stop()
        await container.aclose()
