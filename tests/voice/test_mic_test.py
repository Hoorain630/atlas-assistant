"""Device-list formatting for mic-test (no real audio hardware)."""

from __future__ import annotations

from assistant.voice.mic_test import format_devices

_DEVICES = [
    {"name": "Microphone (Realtek)", "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Speakers (Realtek)", "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Loopback", "max_input_channels": 2, "max_output_channels": 2},
]


def test_marks_defaults_and_io_direction() -> None:
    out = format_devices(_DEVICES, default_in=0, default_out=1)
    lines = out.splitlines()
    assert "[0] Microphone (Realtek) (in) [default input]" in lines[0]
    assert "[1] Speakers (Realtek) (out) [default output]" in lines[1]
    assert "[2] Loopback (in/out)" in lines[2]


def test_empty_device_list() -> None:
    assert "no audio devices" in format_devices([], default_in=-1, default_out=-1)
