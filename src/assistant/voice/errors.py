"""Voice error taxonomy.

Speech I/O failures (mic, model, TTS, playback) are wrapped in
:class:`VoiceError` with a machine-usable ``kind`` so the CLI can print a
clean message (e.g. "install the voice extra") instead of a raw backend
traceback.
"""

from __future__ import annotations

from typing import Literal

from assistant.core.errors import AssistantError

VoiceErrorKind = Literal[
    "backend_missing",  # a required library is not installed (faster-whisper, etc.)
    "no_audio",         # nothing was captured / recording too short
    "device_error",     # microphone or speaker failure
    "auth",             # missing/invalid TTS credentials
    "backend_error",    # the STT/TTS backend failed for another reason
]


class VoiceError(AssistantError):
    """A speech capture / STT / TTS / playback step failed, with a reason."""

    def __init__(self, message: str, *, kind: VoiceErrorKind = "backend_error") -> None:
        super().__init__(message)
        self.kind = kind

    def __str__(self) -> str:
        return f"{super().__str__()} ({self.kind})"
