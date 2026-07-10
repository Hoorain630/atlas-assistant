"""Hands-free streaming voice loop and its ``assistant listen`` entry point.

Wake word -> record with VAD endpointing -> partial transcripts -> chat ->
streaming Cartesia TTS with barge-in. Falls back to Phase-10 simple mode if
streaming can't initialize.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys
import threading
from collections.abc import Callable
from typing import Protocol

from loguru import logger

from assistant.agents.events import VoiceStateChanged
from assistant.brain.conversation import Conversation
from assistant.core.bus import EventBus
from assistant.core.container import Container
from assistant.llm.errors import ProviderError
from assistant.security.secrets import resolve_api_key
from assistant.voice.aec import EchoCanceller, ReferenceTap
from assistant.voice.barge_in import BargeInMonitor
from assistant.voice.errors import VoiceError
from assistant.voice.streaming_stt import RealtimeSttListener, SpeechListener
from assistant.voice.streaming_tts import CartesiaStreamingSpeaker, StreamingSpeaker

_VOICE_SYSTEM_PROMPT = (
    "You are {app_name}, a friendly voice assistant for {display_name} on "
    "their Windows machine. Your replies are spoken aloud, so keep them "
    "short and conversational - usually one or two sentences. Use plain "
    "spoken language: no markdown, code blocks, bullet lists, or emoji."
)


class _Responder(Protocol):
    async def send(self, text: str) -> str: ...


class _BargeMonitor(Protocol):
    sample_rate: int

    def start(self, trigger: threading.Event, reference: ReferenceTap) -> None: ...
    def stop(self) -> None: ...


def _default_partial_sink(text: str) -> None:
    line = text.strip().replace("\n", " ")
    if line:
        sys.stdout.write("\r  ..." + line[:70].ljust(70))
        sys.stdout.flush()


class StreamingVoiceLoop:
    """Orchestrates wake -> partial STT -> reply -> streaming TTS + barge-in."""

    def __init__(
        self,
        *,
        listener: SpeechListener,
        responder: _Responder,
        speaker: StreamingSpeaker,
        barge_in_monitor: _BargeMonitor | None = None,
        emit: Callable[[str], None] = print,
        partial_sink: Callable[[str], None] = _default_partial_sink,
        bus: EventBus | None = None,
    ) -> None:
        self._listener = listener
        self._responder = responder
        self._speaker = speaker
        self._monitor = barge_in_monitor
        self._emit = emit
        self._partial_sink = partial_sink
        self._bus = bus

    async def _publish_state(self, state: str) -> None:
        """Broadcast live voice I/O state (drives the desktop visualizer)."""
        if self._bus is not None:
            with contextlib.suppress(Exception):
                await self._bus.publish(VoiceStateChanged(state=state))

    async def process_once(self) -> None:
        """One full hands-free turn: wake -> transcript -> reply -> speak."""
        await self._publish_state("listening")
        transcript = await self._listener.listen(self._partial_sink)
        self._clear_partial_line()
        if not transcript:
            # Woke but caught no speech (noise/echo or the user paused too
            # long) - say so instead of silently going back to sleep.
            self._emit("(didn't catch that - say the wake word and try again)")
            await self._publish_state("idle")
            return
        self._emit(f"you: {transcript}")
        await self._publish_state("processing")
        try:
            reply = await self._responder.send(transcript)
        except ProviderError as exc:
            self._emit(f"[error] the model call failed: {exc}")
            await self._publish_state("idle")
            return
        self._emit(f"assistant: {reply}")
        await self._publish_state("speaking")
        completed = await self._speak(reply)
        if not completed:
            self._emit("(interrupted)")
            await self._publish_state("interrupted")
        await self._publish_state("idle")
        # Follow-up window: keep listening briefly so the user can answer back
        # without repeating the wake word (and a barge-in IS the user talking).
        self._wakeup_listener()

    def _wakeup_listener(self) -> None:
        wakeup = getattr(self._listener, "wakeup", None)
        if callable(wakeup):
            with contextlib.suppress(Exception):
                wakeup()

    async def _speak(self, text: str) -> bool:
        stop = threading.Event()
        monitor = self._monitor
        reference: ReferenceTap | None = None
        if monitor is not None:
            reference = ReferenceTap(sample_rate=monitor.sample_rate)
            try:
                monitor.start(stop, reference)
            except VoiceError as exc:
                logger.warning("barge-in monitor unavailable this turn: {}", exc)
                monitor = None
                reference = None
        try:
            return await self._speaker.speak(text, stop=stop, reference=reference)
        finally:
            if monitor is not None:
                monitor.stop()

    def _clear_partial_line(self) -> None:
        if self._partial_sink is _default_partial_sink:
            sys.stdout.write("\r" + " " * 78 + "\r")
            sys.stdout.flush()

    async def run(self, *, ready_message: str) -> None:
        """Loop turns until interrupted (Ctrl+C)."""
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signal.SIGINT, stop.set)
        self._emit(ready_message)
        try:
            while not stop.is_set():
                turn = asyncio.ensure_future(self.process_once())
                stopper = asyncio.ensure_future(stop.wait())
                done, _pending = await asyncio.wait(
                    {turn, stopper}, return_when=asyncio.FIRST_COMPLETED
                )
                if turn in done:
                    stopper.cancel()
                    with contextlib.suppress(Exception):
                        turn.result()
                else:
                    turn.cancel()  # Ctrl+C while blocked waiting for a wake word
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await turn
                    break
        finally:
            self._listener.shutdown()
        self._emit("\nBye.")


async def run_streaming_session(
    container: Container,
    *,
    provider: str | None = None,
    new_session: bool = False,
) -> None:
    """Wire up and run the hands-free streaming loop (raises VoiceError to fall back)."""
    settings = container.settings
    voice = settings.voice

    cartesia_key = resolve_api_key(voice.tts_api_key_env)
    if not cartesia_key:
        raise VoiceError(
            f"no Cartesia API key ({voice.tts_api_key_env}) for TTS", kind="auth"
        )
    picovoice_key = resolve_api_key(voice.picovoice_key_env)

    system_prompt = _VOICE_SYSTEM_PROMPT.format(
        app_name=settings.app_name, display_name=settings.user.display_name
    )
    conversation = await Conversation.create(
        container,
        system_prompt=system_prompt,
        provider=voice.provider or provider,
        new_session=new_session,
        max_tokens=voice.max_reply_tokens,
    )

    listener = RealtimeSttListener(voice=voice, picovoice_key=picovoice_key)
    speaker = CartesiaStreamingSpeaker(api_key=cartesia_key, voice=voice)

    # Barge-in needs AEC to avoid self-interrupting on speaker echo. If no AEC
    # backend is available, disable barge-in (same as barge_in: false) rather
    # than crash streaming mode.
    monitor: BargeInMonitor | None = None
    if voice.barge_in:
        try:
            echo_canceller = EchoCanceller(
                sample_rate=voice.sample_rate, stream_delay_ms=voice.aec_stream_delay_ms
            )
            monitor = BargeInMonitor(
                echo_canceller, aggressiveness=voice.barge_in_aggressiveness
            )
        except VoiceError as exc:
            logger.warning("AEC unavailable; barge-in disabled (like barge_in: false): {}", exc)
            print(
                "[voice] echo cancellation unavailable - barge-in disabled for this "
                "session (same as barge_in: false); streaming continues.\n"
            )

    print(f"{settings.app_name} voice (streaming) | loading models...")
    active_words = await asyncio.to_thread(listener.start)

    loop = StreamingVoiceLoop(
        listener=listener,
        responder=conversation,
        speaker=speaker,
        barge_in_monitor=monitor,
        bus=container.bus,  # broadcast live voice state to the desktop visualizer
    )
    wake_hint = " / ".join(f'"{w}"' for w in active_words)
    await loop.run(
        ready_message=(
            f"Listening. Say {wake_hint} to wake me, then speak. Ctrl+C to quit.\n"
        )
    )
