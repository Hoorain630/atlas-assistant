"""Push-to-talk hotkey detection (pynput).

Fires ``on_down`` when the configured key is first pressed and ``on_up``
when it is released, thread-hopping from pynput's listener thread onto the
asyncio loop. Key auto-repeat is debounced so a held key produces exactly
one down/up pair.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from assistant.voice.errors import VoiceError

# Human-friendly names for pynput special keys we support as the PTT key.
_SPECIAL_KEYS = frozenset(
    {"space", "ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l", "alt_r", "shift", "cmd", "tab"}
    | {f"f{n}" for n in range(1, 13)}
)


def resolve_key_spec(name: str) -> tuple[str, str]:
    """Classify a config key name as ('special'|'char', value). Pure/testable."""
    key = name.strip().lower()
    if not key:
        raise VoiceError("push_to_talk_key is empty", kind="backend_error")
    if key in _SPECIAL_KEYS:
        return ("special", key)
    if len(key) == 1:
        return ("char", key)
    raise VoiceError(f"unsupported push-to-talk key '{name}'", kind="backend_error")


class PushToTalkListener:
    """Listens globally for one key, signalling press/release to the loop."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        *,
        key: str,
        on_down: Callable[[], None],
        on_up: Callable[[], None],
    ) -> None:
        self._loop = loop
        self._spec = resolve_key_spec(key)
        self._on_down = on_down
        self._on_up = on_up
        self._is_down = False
        self._listener: Any = None

    def start(self) -> None:
        try:
            from pynput import keyboard
        except ImportError as exc:
            raise VoiceError(
                "push-to-talk needs pynput (part of the 'voice' extra)",
                kind="backend_missing",
            ) from exc
        self._listener = keyboard.Listener(
            on_press=self._on_press, on_release=self._on_release
        )
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def _matches(self, key: Any) -> bool:
        kind, value = self._spec
        if kind == "special":
            name = getattr(key, "name", None)  # pynput Key.<name>
            return name == value
        char = getattr(key, "char", None)  # pynput KeyCode.char
        return char == value

    def _on_press(self, key: Any) -> None:
        if self._is_down or not self._matches(key):
            return
        self._is_down = True
        self._loop.call_soon_threadsafe(self._on_down)

    def _on_release(self, key: Any) -> None:
        if not self._is_down or not self._matches(key):
            return
        self._is_down = False
        self._loop.call_soon_threadsafe(self._on_up)
