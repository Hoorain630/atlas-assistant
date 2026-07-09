"""Orb playback logic: state mapping, crossfade timing, amplitude, glow math.

The visual output (video frames, glow, ring) needs a live check; here we test
only the deterministic logic that drives it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.ui.orb.audio import AmplitudeEnvelope, rms
from assistant.ui.orb.glow import glow_pulse, ring_radii
from assistant.ui.orb.state import (
    ORB_STATES,
    CrossfadeController,
    map_voice_state,
)
from assistant.ui.orb.video import available_clips, clip_path

# -- state mapping -----------------------------------------------------------


@pytest.mark.parametrize(
    ("voice", "orb"),
    [
        ("idle", "idle"),
        ("listening", "listening"),
        ("processing", "thinking"),   # 'thinking' clip <- pipeline 'processing'
        ("speaking", "speaking"),
        ("interrupted", "listening"),
        ("garbage", "idle"),          # unknown -> safe default
    ],
)
def test_map_voice_state(voice: str, orb: str) -> None:
    assert map_voice_state(voice) == orb
    assert map_voice_state(voice) in ORB_STATES


# -- crossfade controller ----------------------------------------------------


def test_starts_settled_on_initial_state() -> None:
    ctrl = CrossfadeController(initial="idle")
    assert ctrl.state == "idle"
    assert ctrl.progress == 1.0
    assert ctrl.is_crossfading is False


def test_transition_begins_a_crossfade() -> None:
    ctrl = CrossfadeController(duration=0.4)
    assert ctrl.transition_to("listening") is True
    assert ctrl.state == "listening"
    assert ctrl.previous == "idle"
    assert ctrl.progress == 0.0
    assert ctrl.is_crossfading is True
    assert ctrl.blend() == ("idle", "listening", 0.0)


def test_advance_progresses_then_clamps() -> None:
    ctrl = CrossfadeController(duration=0.4)
    ctrl.transition_to("speaking")
    assert ctrl.advance(0.2) is True
    assert ctrl.progress == pytest.approx(0.5)
    assert ctrl.advance(0.2) is False       # reaches 1.0
    assert ctrl.progress == 1.0
    assert ctrl.is_crossfading is False
    assert ctrl.advance(0.2) is False       # settled: no more animation


def test_transition_to_same_state_is_noop() -> None:
    ctrl = CrossfadeController()
    ctrl.transition_to("thinking")
    ctrl.advance(999)  # settle
    assert ctrl.transition_to("thinking") is False
    assert ctrl.progress == 1.0


def test_reinterrupt_midfade_keeps_blend_continuous() -> None:
    ctrl = CrossfadeController(duration=0.4)
    ctrl.transition_to("listening")
    ctrl.advance(0.2)  # halfway idle -> listening
    ctrl.transition_to("speaking")  # interrupt
    # The in-flight target becomes the new 'from' so the fade stays continuous.
    assert ctrl.previous == "listening"
    assert ctrl.state == "speaking"
    assert ctrl.progress == 0.0


def test_zero_duration_rejected() -> None:
    with pytest.raises(ValueError):
        CrossfadeController(duration=0.0)


# -- amplitude envelope ------------------------------------------------------


def test_envelope_attacks_faster_than_it_releases() -> None:
    env = AmplitudeEnvelope(attack=0.6, release=0.12)
    rise = env.push(1.0)                       # from 0
    assert rise == pytest.approx(0.6)
    settled = AmplitudeEnvelope(attack=0.6, release=0.12)
    settled._level = 0.6                       # noqa: SLF001 - set a known level
    drop = 0.6 - settled.push(0.0)
    assert drop < rise                         # falls slower than it rose


def test_envelope_decays_to_zero_and_clamps() -> None:
    env = AmplitudeEnvelope()
    env.push(5.0)                              # clamped to 1.0
    assert env.level <= 1.0
    for _ in range(300):
        env.decay()
    assert env.level == 0.0


@pytest.mark.parametrize(
    ("samples", "expected"),
    [([], 0.0), ([0.0, 0.0], 0.0), ([0.5, -0.5], 0.5), ([1.0, -1.0], 1.0)],
)
def test_rms(samples: list[float], expected: float) -> None:
    assert rms(samples) == pytest.approx(expected)


def test_rms_gain_clamps() -> None:
    assert rms([0.5], gain=10.0) == 1.0        # clamped to 1.0


# -- glow + ring math --------------------------------------------------------


@pytest.mark.parametrize("state", ORB_STATES)
def test_glow_pulse_in_range(state: str) -> None:
    for step in range(50):
        value = glow_pulse(state, step * 0.37, amplitude=0.5)
        assert 0.0 <= value <= 1.0


def test_speaking_glow_tracks_amplitude() -> None:
    quiet = glow_pulse("speaking", 1.0, amplitude=0.0)
    loud = glow_pulse("speaking", 1.0, amplitude=1.0)
    assert loud > quiet


def test_idle_glow_is_calm() -> None:
    values = [glow_pulse("idle", step * 0.3) for step in range(60)]
    assert all(0.4 <= v <= 0.6 for v in values)  # gentle breathing band


def test_ring_radii_react_to_level() -> None:
    assert ring_radii(0.5, 0, 0.0) == []
    quiet = ring_radii(0.0, 24, 0.0)
    loud = ring_radii(1.0, 24, 0.0)
    assert len(quiet) == len(loud) == 24
    assert all(0.0 <= v <= 1.0 for v in quiet + loud)
    assert max(loud) > max(quiet)  # louder -> longer segments


# -- asset-path convention ---------------------------------------------------


def test_clip_path_convention(tmp_path: Path) -> None:
    assert clip_path(tmp_path, "idle") == tmp_path / "orb" / "idle.mp4"


def test_available_clips_empty_until_assets_dropped(tmp_path: Path) -> None:
    assert available_clips(tmp_path) == {}
    (tmp_path / "orb").mkdir()
    (tmp_path / "orb" / "speaking.mp4").write_bytes(b"stub")
    assert set(available_clips(tmp_path)) == {"speaking"}


# -- Qt smoke (no visual assertions) -----------------------------------------


def test_orb_widget_follows_voice_state(qtbot, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from assistant.ui.orb.orb_widget import OrbWidget

    orb = OrbWidget(diameter=80, assets_dir=tmp_path)  # no clips -> glow fallback
    qtbot.addWidget(orb)
    assert orb.state == "idle"
    assert orb.uses_video is False

    orb.set_voice_state("processing")
    assert orb.state == "thinking"
    orb.set_voice_state("speaking")
    orb.set_amplitude(0.9)
    orb._tick()  # advances animation + envelope without raising  # noqa: SLF001
    assert orb.state == "speaking"


def test_orb_amplitude_target(qtbot, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from assistant.ui.orb.orb_widget import OrbWidget

    orb = OrbWidget(diameter=64, assets_dir=tmp_path)
    qtbot.addWidget(orb)

    orb.set_amplitude(0.6)
    assert orb._amplitude_target() == pytest.approx(0.6)  # recent real amplitude wins

    orb._last_real_amp = 0.0  # make the real sample stale (idle -> silent)
    assert orb._amplitude_target() == 0.0

    orb.set_voice_state("speaking")  # speaking + no real amp -> synthetic pulse keeps it alive
    orb._last_real_amp = 0.0
    synthetic = orb._amplitude_target()
    assert 0.0 < synthetic <= 1.0
