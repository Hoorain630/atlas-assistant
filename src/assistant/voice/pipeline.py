"""The push-to-talk voice loop and the ``assistant listen`` entry point.

Hold the hotkey to record; release to transcribe (local Whisper), send the
transcript through the shared conversation pipeline (Phases 2-4), and speak
the reply (Cartesia). Non-streaming and single-turn-at-a-time by design -
wake words and streaming come next.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
from collections.abc import Callable
from typing import Any, Protocol

from loguru import logger

from assistant.brain.conversation import Conversation
from assistant.core.container import Container
from assistant.llm.errors import ProviderError
from assistant.security.secrets import resolve_api_key
from assistant.voice.capture import AudioRecorder
from assistant.voice.errors import VoiceError
from assistant.voice.hotkey import PushToTalkListener
from assistant.voice.stt import WhisperTranscriber
from assistant.voice.tts import CartesiaSpeaker

_VOICE_SYSTEM_PROMPT = (
    "You are {app_name}, a friendly voice assistant for {display_name} on "
    "their Windows machine. Your replies are spoken aloud, so keep them "
    "short and conversational - usually one or two sentences. Use plain "
    "spoken language: no markdown, code blocks, bullet lists, or emoji. If "
    "you need to list things, say them in a natural sentence."
)


class _Recorder(Protocol):
    sample_rate: int

    def start(self) -> None: ...
    def stop(self) -> Any: ...
    def duration_seconds(self, audio: Any) -> float: ...


class _Transcriber(Protocol):
    async def transcribe(self, audio: Any) -> str: ...


class _Responder(Protocol):
    async def send(self, text: str) -> str: ...


class _Speaker(Protocol):
    async def speak(self, text: str) -> None: ...


class VoiceLoop:
    """Push-to-talk state machine: record -> transcribe -> reply -> speak.

    States are ``idle`` -> ``recording`` (key held) -> ``processing`` (key
    released, doing the work) -> ``idle``. Presses during ``processing`` are
    ignored so turns never overlap.
    """

    def __init__(
        self,
        *,
        recorder: _Recorder,
        transcriber: _Transcriber,
        responder: _Responder,
        speaker: _Speaker,
        min_audio_seconds: float = 0.3,
        emit: Callable[[str], None] = print,
    ) -> None:
        self._recorder = recorder
        self._transcriber = transcriber
        self._responder = responder
        self._speaker = speaker
        self._min_audio = min_audio_seconds
        self._emit = emit
        self._state = "idle"

    @property
    def state(self) -> str:
        return self._state

    async def on_ptt_down(self) -> None:
        """Key pressed: start recording (ignored unless idle)."""
        if self._state != "idle":
            return
        try:
            self._recorder.start()
        except VoiceError as exc:
            self._emit(f"[error] {exc}")
            return
        self._state = "recording"
        self._emit("listening...")

    async def on_ptt_up(self) -> None:
        """Key released: transcribe, answer, and speak the reply."""
        if self._state != "recording":
            return
        self._state = "processing"
        try:
            audio = self._recorder.stop()
            if self._recorder.duration_seconds(audio) < self._min_audio:
                self._emit("(too short - hold the key while you speak)")
                return
            transcript = await self._transcriber.transcribe(audio)
            if not transcript.strip():
                self._emit("(didn't catch that)")
                return
            self._emit(f"you: {transcript}")
            reply = await self._responder.send(transcript)
            self._emit(f"assistant: {reply}")
            self._emit("speaking...")
            await self._speaker.speak(reply)
        except VoiceError as exc:
            self._emit(f"[error] {exc}")
        except ProviderError as exc:
            self._emit(f"[error] the model call failed: {exc}")
        except Exception:
            logger.opt(exception=True).error("Voice turn failed unexpectedly")
            self._emit("[error] something went wrong - try again")
        finally:
            self._state = "idle"

    async def run(self, *, key: str, ready_message: str) -> None:
        """Install the hotkey and run until interrupted (Ctrl+C)."""
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()

        def _spawn(coro_factory: Callable[[], Any]) -> None:
            # Called on the loop thread by the hotkey; fire-and-forget a task.
            asyncio.ensure_future(coro_factory())

        listener = PushToTalkListener(
            loop,
            key=key,
            on_down=lambda: _spawn(self.on_ptt_down),
            on_up=lambda: _spawn(self.on_ptt_up),
        )
        listener.start()

        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signal.SIGINT, stop.set)
        self._emit(ready_message)
        try:
            await stop.wait()
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            listener.stop()
        self._emit("\nBye.")


async def run_voice_session(
    container: Container,
    *,
    provider: str | None = None,
    new_session: bool = False,
) -> None:
    """Entry point for ``assistant listen``: streaming mode, simple fallback.

    In streaming mode, any initialization failure (missing wake-word key,
    backend, or device) degrades to the Phase-10 push-to-talk loop rather
    than aborting - so voice always works if the base 'voice' extra is set.
    """
    if container.settings.voice.mode == "streaming":
        from assistant.voice.streaming_pipeline import run_streaming_session

        try:
            await run_streaming_session(container, provider=provider, new_session=new_session)
            return
        except VoiceError as exc:
            logger.warning("Streaming voice unavailable ({}); falling back to simple mode", exc)
            print(
                f"[voice] streaming mode unavailable: {exc}\n"
                f"[voice] falling back to simple push-to-talk mode.\n"
            )
    await run_simple_session(container, provider=provider, new_session=new_session)


async def run_simple_session(
    container: Container,
    *,
    provider: str | None = None,
    new_session: bool = False,
) -> None:
    """Wire up and run the Phase-10 push-to-talk loop."""
    settings = container.settings
    voice = settings.voice

    api_key = resolve_api_key(voice.tts_api_key_env)
    if not api_key:
        raise VoiceError(
            f"no Cartesia API key found - set {voice.tts_api_key_env} in .env "
            f"or via 'assistant secrets set {voice.tts_api_key_env}'",
            kind="auth",
        )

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

    recorder = AudioRecorder(sample_rate=voice.sample_rate)
    transcriber = WhisperTranscriber(
        model=voice.stt_model,
        device=voice.stt_device,
        compute_type=voice.stt_compute_type,
        language=voice.stt_language,
    )
    speaker = CartesiaSpeaker(
        api_key=api_key,
        model=voice.tts_model,
        voice_id=voice.tts_voice_id,
        sample_rate=voice.tts_sample_rate,
    )

    print(f"{settings.app_name} voice | loading speech model '{voice.stt_model}'...")
    await asyncio.to_thread(transcriber.load)

    key_label = voice.push_to_talk_key.upper()
    loop = VoiceLoop(
        recorder=recorder,
        transcriber=transcriber,
        responder=conversation,
        speaker=speaker,
        min_audio_seconds=voice.min_audio_seconds,
    )
    await loop.run(
        key=voice.push_to_talk_key,
        ready_message=f"Ready. Hold [{key_label}] to talk, release to send. Ctrl+C to quit.\n",
    )
