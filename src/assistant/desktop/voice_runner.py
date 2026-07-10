"""Hands-free voice inside the desktop shell.

Runs the Phase-11 streaming voice loop (wake word -> VAD -> Whisper ->
streaming TTS with barge-in) as a background task on the qasync loop, with
the **agent pipeline** as the responder - so a spoken request gets the same
tools/agents as a typed one, and the transcript lands in the chat panel.

Everything degrades gracefully: missing extras, key, or mic mean the desktop
simply stays text-only (a notification says why), never a crash. The TTS
speaker's per-block level feeds the orb's audio-reactive speaking ring via a
thread-safe Qt signal.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from loguru import logger

from assistant.core.container import Container
from assistant.security.secrets import resolve_api_key
from assistant.voice.errors import VoiceError

if TYPE_CHECKING:
    from assistant.desktop.bridge import UiBridge


class _Pipeline(Protocol):
    async def run(self, utterance: str) -> str: ...


class PipelineResponder:
    """Adapts the agent pipeline to the voice loop's responder contract.

    Also mirrors the spoken exchange into the UI transcript through the
    bridge's existing signals.
    """

    def __init__(self, pipeline: _Pipeline, bridge: UiBridge) -> None:
        self._pipeline = pipeline
        self._bridge = bridge

    async def send(self, text: str) -> str:
        self._bridge.userMessage.emit(text)
        reply = await self._pipeline.run(text)
        self._bridge.responseReceived.emit(reply)
        return reply


class DesktopVoice:
    """Owns the background voice task; ``aclose()`` shuts it down cleanly.

    Turn errors are isolated: one failed turn (a TTS hiccup, a rate-limited
    provider) must never kill voice for the rest of the session. After several
    consecutive failures we notify once and back off, but keep listening.
    """

    _FAILURE_NOTIFY_AFTER = 3
    _FAILURE_BACKOFF_SECONDS = 15.0

    def __init__(
        self,
        loop: Any,
        listener: Any,
        wake_words: tuple[str, ...],
        *,
        on_trouble: Callable[[str], None] | None = None,
    ) -> None:
        self._loop = loop
        self._listener = listener
        self.wake_words = wake_words
        self._on_trouble = on_trouble
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.ensure_future(self._run_forever())

    async def _run_forever(self) -> None:
        failures = 0
        while True:
            try:
                await self._loop.process_once()
                failures = 0
            except asyncio.CancelledError:
                raise
            except Exception:
                failures += 1
                logger.opt(exception=True).error(
                    "Voice turn failed ({} consecutive); continuing to listen", failures
                )
                if failures == self._FAILURE_NOTIFY_AFTER and self._on_trouble is not None:
                    with contextlib.suppress(Exception):
                        self._on_trouble(
                            "Several voice turns failed in a row - see the logs. "
                            "Still listening; typing works as usual."
                        )
                if failures >= self._FAILURE_NOTIFY_AFTER:
                    await asyncio.sleep(self._FAILURE_BACKOFF_SECONDS)

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        with contextlib.suppress(Exception):
            self._listener.shutdown()


async def start_desktop_voice(
    container: Container, pipeline: _Pipeline, bridge: UiBridge
) -> DesktopVoice | None:
    """Build and start hands-free voice for the desktop; None if unavailable.

    Mirrors ``run_streaming_session`` wiring, but: the responder is the agent
    pipeline, transcripts mirror into the UI, all output goes to the log
    (never stdout), and the speaker streams its playback level to the orb.
    """
    voice = container.settings.voice
    if not voice.in_desktop:
        logger.info("Desktop voice disabled by config (voice.in_desktop: false)")
        return None
    if voice.mode != "streaming":
        logger.info("Desktop voice needs voice.mode=streaming; running text-only")
        return None

    try:
        return await _build(container, pipeline, bridge)
    except VoiceError as exc:
        logger.warning("Desktop voice unavailable ({}); running text-only", exc)
        bridge.notification.emit("Voice unavailable", str(exc))
        return None
    except Exception:
        logger.opt(exception=True).error("Desktop voice failed to start; running text-only")
        bridge.notification.emit("Voice unavailable", "unexpected startup error (see logs)")
        return None


async def _build(
    container: Container, pipeline: _Pipeline, bridge: UiBridge
) -> DesktopVoice:
    from assistant.voice.aec import EchoCanceller
    from assistant.voice.barge_in import BargeInMonitor
    from assistant.voice.streaming_pipeline import StreamingVoiceLoop
    from assistant.voice.streaming_stt import RealtimeSttListener
    from assistant.voice.streaming_tts import CartesiaStreamingSpeaker

    voice = container.settings.voice
    cartesia_key = resolve_api_key(voice.tts_api_key_env)
    if not cartesia_key:
        raise VoiceError(f"no Cartesia API key ({voice.tts_api_key_env}) for TTS", kind="auth")

    listener = RealtimeSttListener(
        voice=voice, picovoice_key=resolve_api_key(voice.picovoice_key_env)
    )
    speaker = CartesiaStreamingSpeaker(
        api_key=cartesia_key,
        voice=voice,
        # Called on the playback worker thread; Qt queues the signal emit.
        level_callback=bridge.ttsLevel.emit,
    )

    monitor: BargeInMonitor | None = None
    if voice.barge_in:
        try:
            canceller = EchoCanceller(
                sample_rate=voice.sample_rate, stream_delay_ms=voice.aec_stream_delay_ms
            )
            monitor = BargeInMonitor(canceller, aggressiveness=voice.barge_in_aggressiveness)
        except VoiceError as exc:
            logger.warning("AEC unavailable; desktop barge-in disabled: {}", exc)

    logger.info("Desktop voice: loading wake-word/STT models...")
    active_words = await asyncio.to_thread(listener.start)

    loop = StreamingVoiceLoop(
        listener=listener,
        responder=PipelineResponder(pipeline, bridge),
        speaker=speaker,
        barge_in_monitor=monitor,
        emit=logger.info,          # never print from the GUI process
        partial_sink=lambda _t: None,
        bus=container.bus,         # voice states drive the orb via the bridge
    )
    runner = DesktopVoice(
        loop,
        listener,
        tuple(active_words),
        on_trouble=lambda body: bridge.notification.emit("Voice trouble", body),
    )
    runner.start()
    logger.info("Desktop voice ready (say {})", " / ".join(active_words))
    return runner
