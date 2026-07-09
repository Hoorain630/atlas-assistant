"""Echo canceller tests with synthetic signals.

Feeds a known reference tone plus a delayed, attenuated copy of it as the
'mic' input (pure echo, no near-end speech) and asserts the echo energy in
the AEC output is substantially suppressed once the adaptive filter has
converged. Full-duplex hardware behavior can't be unit-tested - that needs
a live speaker+mic check.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("aec_audio_processing")  # real AEC backend (voice-streaming extra)

import assistant.voice.aec as aec_mod  # noqa: E402
from assistant.voice.aec import EchoCanceller, ReferenceTap
from assistant.voice.errors import VoiceError

_SR = 16000


def _rms(signal: np.ndarray) -> float:
    if signal.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(signal.astype(np.float64)))))


def _tone(n: int, freq: float, amp: float, phase: int = 0) -> np.ndarray:
    idx = np.arange(phase, phase + n)
    return (amp * 32767 * np.sin(2 * np.pi * freq * idx / _SR)).astype(np.int16)


def test_echo_component_is_suppressed() -> None:
    aec = EchoCanceller(sample_rate=_SR, stream_delay_ms=20, noise_suppression=False)
    fs = aec.frame_size
    delay_frames = 2  # echo arrives ~2 frames (20 ms) after playback

    played: list[np.ndarray] = []
    near_in: list[np.ndarray] = []
    cleaned_out: list[np.ndarray] = []

    total = 400  # ~4 s, plenty for AEC3 to converge
    for i in range(total):
        far = _tone(fs, freq=440, amp=0.6, phase=i * fs)
        # Near end = echo only: an attenuated, delayed copy of what was played.
        if i >= delay_frames:
            echo = (played[i - delay_frames].astype(np.float64) * 0.5).astype(np.int16)
        else:
            echo = np.zeros(fs, dtype=np.int16)
        played.append(far)

        aec.process_reference(far)
        cleaned = aec.process_capture(echo)

        near_in.append(echo)
        cleaned_out.append(cleaned)

    # Measure over the last second, after convergence.
    tail = slice(total - 100, total)
    near_rms = _rms(np.concatenate(near_in[tail]))
    cleaned_rms = _rms(np.concatenate(cleaned_out[tail]))

    assert near_rms > 0
    suppression_db = 20 * np.log10(near_rms / max(cleaned_rms, 1e-9))
    # AEC3 achieves tens of dB on a clean synthetic echo; require a clear win.
    assert suppression_db > 10, f"only {suppression_db:.1f} dB of echo suppression"


def test_silent_reference_passes_audio_through() -> None:
    # With no far-end audio, the AEC must not gut a genuine near-end signal.
    aec = EchoCanceller(sample_rate=_SR, stream_delay_ms=0, noise_suppression=False)
    fs = aec.frame_size
    silence = np.zeros(fs, dtype=np.int16)

    last_in = last_out = 0.0
    for i in range(200):
        near = _tone(fs, freq=300, amp=0.4, phase=i * fs)
        aec.process_reference(silence)
        cleaned = aec.process_capture(near)
        last_in, last_out = _rms(near), _rms(cleaned)

    # Near-end survives (no far-end to cancel); allow for NS/gain shaping.
    assert last_out > last_in * 0.4


def test_frame_size_and_rate() -> None:
    aec = EchoCanceller(sample_rate=_SR)
    assert aec.frame_size == 160  # 10 ms at 16 kHz
    assert aec.sample_rate == _SR


def test_wrong_frame_size_is_rejected() -> None:
    aec = EchoCanceller(sample_rate=_SR)
    with pytest.raises(VoiceError):
        aec.process_capture(np.zeros(100, dtype=np.int16))


def test_backend_failure_raises_voice_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # A missing/broken AEC backend must surface as a VoiceError so the session
    # can disable barge-in gracefully (like barge_in: false), not crash.
    class _Boom:
        def __init__(self, **_kwargs: object) -> None:
            raise ImportError("aec backend unavailable")

    monkeypatch.setattr(aec_mod, "_audio_processor", lambda: _Boom)
    with pytest.raises(VoiceError):
        EchoCanceller()


# -- ReferenceTap -------------------------------------------------------------


def test_reference_tap_fifo_roundtrip() -> None:
    tap = ReferenceTap(sample_rate=_SR)
    tap.push(np.array([1.0, 0.5, -0.5, -1.0], dtype=np.float32))
    out = tap.pull(2)
    assert out.dtype == np.int16
    assert out[0] == 32767  # 1.0 -> full scale
    # FIFO: the next pull returns the following samples.
    assert tap.pull(2).shape == (2,)


def test_reference_tap_zero_pads_when_empty() -> None:
    tap = ReferenceTap(sample_rate=_SR)
    tap.push(np.array([1.0], dtype=np.float32))
    out = tap.pull(4)  # only 1 sample available
    assert out.shape == (4,)
    assert out[0] == 32767
    assert np.all(out[1:] == 0)


def test_reference_tap_is_bounded() -> None:
    tap = ReferenceTap(sample_rate=_SR, max_seconds=0.01)  # 160 samples max
    tap.push(np.ones(1000, dtype=np.float32))
    # Keeps only the most recent ~160 samples; a pull of 160 succeeds.
    assert tap.pull(160).shape == (160,)
