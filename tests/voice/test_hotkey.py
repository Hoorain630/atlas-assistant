"""Push-to-talk key resolution and match logic (no real pynput listener)."""

from __future__ import annotations

import pytest

from assistant.voice.errors import VoiceError
from assistant.voice.hotkey import PushToTalkListener, resolve_key_spec


def test_resolves_special_keys() -> None:
    assert resolve_key_spec("space") == ("special", "space")
    assert resolve_key_spec("F9") == ("special", "f9")
    assert resolve_key_spec("ctrl") == ("special", "ctrl")


def test_resolves_single_char() -> None:
    assert resolve_key_spec("x") == ("char", "x")
    assert resolve_key_spec("T") == ("char", "t")


def test_rejects_unknown_multichar_key() -> None:
    with pytest.raises(VoiceError):
        resolve_key_spec("escapekey")


def test_rejects_empty_key() -> None:
    with pytest.raises(VoiceError):
        resolve_key_spec("   ")


class _Key:
    """Stand-in for a pynput special Key (has .name)."""

    def __init__(self, name: str) -> None:
        self.name = name


class _KeyCode:
    """Stand-in for a pynput KeyCode (has .char)."""

    def __init__(self, char: str) -> None:
        self.char = char


def _listener(key: str) -> PushToTalkListener:
    # loop is unused by _matches; None is fine for this pure check.
    return PushToTalkListener(None, key=key, on_down=lambda: None, on_up=lambda: None)  # type: ignore[arg-type]


def test_matches_special_key() -> None:
    listener = _listener("space")
    assert listener._matches(_Key("space")) is True
    assert listener._matches(_Key("enter")) is False
    assert listener._matches(_KeyCode("a")) is False


def test_matches_char_key() -> None:
    listener = _listener("v")
    assert listener._matches(_KeyCode("v")) is True
    assert listener._matches(_KeyCode("b")) is False
    assert listener._matches(_Key("space")) is False
