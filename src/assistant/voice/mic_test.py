"""Audio device diagnostics and a one-shot mic check (``assistant mic-test``).

Lists input/output devices, records a fixed window, reports the captured
level, transcribes it, and (if a Cartesia key is set) speaks it back - a
quick way to confirm the microphone, STT, and speaker all work before
relying on the push-to-talk loop.
"""

from __future__ import annotations

import asyncio
from typing import Any

from assistant.core.container import Container
from assistant.security.secrets import resolve_api_key
from assistant.voice.errors import VoiceError
from assistant.voice.stt import WhisperTranscriber
from assistant.voice.tts import CartesiaSpeaker

# Peak below this over a whole recording means "effectively silent".
_SILENCE_PEAK = 0.005


def format_devices(devices: list[dict[str, Any]], default_in: int, default_out: int) -> str:
    """Render a sounddevice device list, marking the defaults. Pure/testable."""
    lines: list[str] = []
    for index, device in enumerate(devices):
        io: list[str] = []
        if device.get("max_input_channels", 0) > 0:
            io.append("in")
        if device.get("max_output_channels", 0) > 0:
            io.append("out")
        marks = ""
        if index == default_in:
            marks += " [default input]"
        if index == default_out:
            marks += " [default output]"
        lines.append(f"  [{index}] {device.get('name', '?')} ({'/'.join(io) or 'n/a'}){marks}")
    return "\n".join(lines) if lines else "  (no audio devices found)"


def list_devices() -> str:
    sd = _sounddevice()
    try:
        devices = list(sd.query_devices())
        default_in, default_out = sd.default.device
    except Exception as exc:
        raise VoiceError(f"could not query audio devices: {exc}", kind="device_error") from exc
    return format_devices(devices, int(default_in), int(default_out))


def _record(seconds: float, sample_rate: int) -> Any:
    import numpy as np

    sd = _sounddevice()
    try:
        recording = sd.rec(
            int(seconds * sample_rate), samplerate=sample_rate, channels=1, dtype="float32"
        )
        sd.wait()
    except Exception as exc:
        raise VoiceError(f"recording failed: {exc}", kind="device_error") from exc
    return np.asarray(recording, dtype=np.float32).reshape(-1)


async def run_mic_test(container: Container, *, seconds: float = 5.0) -> None:
    """List devices, record a window, transcribe it, and play it back."""
    import numpy as np

    voice = container.settings.voice
    print("Audio devices:")
    print(list_devices())
    print()

    transcriber = WhisperTranscriber(
        model=voice.stt_model,
        device=voice.stt_device,
        compute_type=voice.stt_compute_type,
        language=voice.stt_language,
    )
    print(f"Loading speech model '{voice.stt_model}'...")
    await asyncio.to_thread(transcriber.load)

    print(f"\n>>> Recording for {seconds:g} seconds - SAY SOMETHING NOW <<<")
    audio = await asyncio.to_thread(_record, seconds, voice.sample_rate)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    rms = float(np.sqrt(np.mean(np.square(audio)))) if len(audio) else 0.0
    print(f"Captured {len(audio)} samples | peak {peak:.3f} | rms {rms:.3f}")
    if peak < _SILENCE_PEAK:
        print(
            "  WARNING: level is near-silent. The mic may be muted or the "
            "default input device may be wrong - see the device list above."
        )

    transcript = await transcriber.transcribe(audio)
    print(f"Whisper heard: {transcript!r}")

    api_key = resolve_api_key(voice.tts_api_key_env)
    if not transcript.strip():
        print("(nothing to play back)")
        return
    if not api_key:
        print(f"(no {voice.tts_api_key_env} set - skipping the speaker test)")
        return
    speaker = CartesiaSpeaker(
        api_key=api_key,
        model=voice.tts_model,
        voice_id=voice.tts_voice_id,
        sample_rate=voice.tts_sample_rate,
    )
    print("Playing it back through Cartesia...")
    await speaker.speak(f"I heard you say: {transcript}")
    print("Done.")


def _sounddevice() -> Any:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise VoiceError(
            "audio needs sounddevice (part of the 'voice' extra)", kind="backend_missing"
        ) from exc
    return sd
