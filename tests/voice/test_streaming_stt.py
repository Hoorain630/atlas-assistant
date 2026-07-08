"""Wake-word availability logic for the streaming listener."""

from __future__ import annotations

from assistant.voice.streaming_stt import active_wake_words


def test_porcupine_keeps_only_builtin_words() -> None:
    active, inactive = active_wake_words(
        "pvporcupine", ("jarvis", "computer", "atlas", "assistant")
    )
    assert active == ["jarvis", "computer"]
    assert inactive == ["atlas", "assistant"]


def test_porcupine_is_case_insensitive() -> None:
    active, inactive = active_wake_words("pvporcupine", ("Jarvis", "Computer"))
    assert active == ["Jarvis", "Computer"]
    assert inactive == []


def test_openwakeword_keeps_only_bundled_words() -> None:
    # OpenWakeWord ships 'jarvis' (hey_jarvis); computer/atlas/assistant do not.
    active, inactive = active_wake_words(
        "openwakeword", ("jarvis", "computer", "atlas", "assistant")
    )
    assert active == ["jarvis"]
    assert inactive == ["computer", "atlas", "assistant"]


def test_openwakeword_supports_jarvis_by_default() -> None:
    active, inactive = active_wake_words("openwakeword", ("jarvis",))
    assert active == ["jarvis"] and inactive == []
