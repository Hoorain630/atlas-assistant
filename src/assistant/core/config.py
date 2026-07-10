"""Typed application settings.

Configuration is layered; highest priority wins:

1. explicit keyword overrides passed to :func:`load_settings` (CLI flags)
2. environment variables (``ASSISTANT_*``, nested keys via ``__``)
3. the ``.env`` file in the working directory
4. the selected named profile in ``config/config.yaml``
5. the ``defaults`` section of ``config/config.yaml``
6. field defaults declared on the models below

Profiles let one machine hold multiple named setups (e.g. ``default``,
``dev``, ``quiet``); a profile is a partial document deep-merged over
``defaults``.
"""

from __future__ import annotations

import os
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from assistant.core.errors import ConfigurationError

DEFAULT_CONFIG_PATH = Path("config") / "config.yaml"

_LOG_LEVELS = frozenset({"TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"})

# Carries the merged YAML document to the settings source during construction.
# A ContextVar (rather than a module global) keeps concurrent loads isolated.
_yaml_layer: ContextVar[dict[str, Any] | None] = ContextVar("assistant_yaml_layer", default=None)


class LoggingSettings(BaseModel):
    """Sink configuration for :mod:`assistant.core.logging`."""

    level: str = "INFO"
    directory: Path = Path("logs")
    rotation: str = "10 MB"
    retention: str = "14 days"

    @field_validator("level", mode="before")
    @classmethod
    def _normalize_level(cls, value: object) -> str:
        level = str(value).upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"unknown log level {value!r}; expected one of {sorted(_LOG_LEVELS)}")
        return level


class UserSettings(BaseModel):
    """Facts about the person the assistant is serving."""

    display_name: str = "there"
    locale: str = "en-US"


class LLMProviderSettings(BaseModel):
    """One entry under ``llm.providers``.

    ``type`` selects the adapter; the rest parameterizes it. Providers that
    speak the OpenAI wire format (Groq, OpenRouter, Ollama, LM Studio) are
    ``openai_compat`` entries with a ``base_url`` - config, not code.
    """

    type: Literal["anthropic", "gemini", "groq", "ollama", "openai_compat", "xai"]
    model: str
    api_key_env: str | None = None
    base_url: str | None = None
    max_tokens: int = Field(default=8192, ge=1)
    stream_usage: bool = True  # openai_compat only: request a usage chunk when streaming


def _default_llm_providers() -> dict[str, LLMProviderSettings]:
    return {
        "anthropic": LLMProviderSettings(
            type="anthropic", model="claude-opus-4-8", api_key_env="ANTHROPIC_API_KEY"
        ),
        "openai": LLMProviderSettings(
            type="openai_compat", model="gpt-4o", api_key_env="OPENAI_API_KEY"
        ),
    }


class LLMSettings(BaseModel):
    """The ``llm`` configuration section."""

    default: str = "anthropic"
    fallback: str | None = None
    """Provider to retry on when a request fails retryably (rate limit,
    timeout, 5xx) - e.g. groq's free tier hitting its daily token cap fails
    over to gemini. None disables failover."""
    providers: dict[str, LLMProviderSettings] = Field(default_factory=_default_llm_providers)

    @model_validator(mode="after")
    def _default_must_exist(self) -> LLMSettings:
        if self.default not in self.providers:
            available = ", ".join(sorted(self.providers)) or "(none)"
            raise ValueError(
                f"llm.default is {self.default!r} but configured providers are: {available}"
            )
        if self.fallback is not None and self.fallback not in self.providers:
            available = ", ".join(sorted(self.providers)) or "(none)"
            raise ValueError(
                f"llm.fallback is {self.fallback!r} but configured providers are: {available}"
            )
        return self


class LongTermMemorySettings(BaseModel):
    """The ``memory.long_term`` configuration section (semantic memory)."""

    enabled: bool = True

    recall_limit: int = Field(default=4, ge=1)
    """Maximum long-term memories injected into context per turn."""

    min_similarity: float = Field(default=0.25, ge=0.0, le=1.0)
    """Cosine-similarity floor below which a memory is never recalled."""

    dedupe_similarity: float = Field(default=0.9, ge=0.0, le=1.0)
    """Storing text at least this similar to an existing item updates it instead."""

    half_life_days: float = Field(default=30.0, gt=0.0)
    """Recency half-life used for recall ranking and importance decay."""

    prune_below: float = Field(default=0.2, ge=0.0, le=1.0)
    """Decay routine deletes items whose decayed importance falls below this."""

    consolidate_after_idle_minutes: int = Field(default=240, ge=0)
    """A session must be idle this long before it is condensed into memories."""

    consolidate_on_start: bool = True
    """Run consolidation + decay in the background when a chat starts."""


class PermissionListSettings(BaseModel):
    """Glob allow/block lists for plugin permissions. Block wins."""

    allow: tuple[str, ...] = ("*",)
    block: tuple[str, ...] = ()


class SecuritySettings(BaseModel):
    """The ``security`` configuration section (per-profile via overlays)."""

    permissions: PermissionListSettings = Field(default_factory=PermissionListSettings)

    confirm_timeout_seconds: float = Field(default=60.0, gt=0)
    """Unanswered confirmation prompts deny after this long (fail-closed)."""

    audit_enabled: bool = True
    """Write every attempted action to data/audit.jsonl."""

    secrets_backend: Literal["auto", "keyring", "file"] = "auto"
    """'auto' prefers the OS keyring, falling back to an encrypted file."""


_DEFAULT_SHELL_ALLOWLIST: tuple[str, ...] = (
    "dir", "echo", "whoami", "hostname", "ver", "date", "time", "cd",
    "type", "where", "findstr", "tree", "ipconfig", "ping", "tracert",
    "nslookup", "netstat", "tasklist", "systeminfo", "getmac",
    "git", "python", "pip", "node", "npm", "dotnet", "go",
)


class ShellSettings(BaseModel):
    """Command allow-list and limits for the shell plugin."""

    allowlist: tuple[str, ...] = _DEFAULT_SHELL_ALLOWLIST
    """Base commands runnable without the explicit ``allow_unlisted`` opt-in."""

    timeout_seconds: float = Field(default=30.0, gt=0)


class PowerAutomationSettings(BaseModel):
    """Power-action behavior."""

    countdown_seconds: int = Field(default=30, ge=0)
    """Cancellable delay before a restart/shutdown actually fires."""


class FileAutomationSettings(BaseModel):
    """Limits for the file-operations plugin."""

    search_max_results: int = Field(default=100, ge=1)


class AutomationSettings(BaseModel):
    """The ``automation`` configuration section (high-risk plugin tuning)."""

    shell: ShellSettings = Field(default_factory=ShellSettings)
    power: PowerAutomationSettings = Field(default_factory=PowerAutomationSettings)
    files: FileAutomationSettings = Field(default_factory=FileAutomationSettings)


class VisionSettings(BaseModel):
    """The ``vision`` configuration section (OCR + screen understanding)."""

    ocr_backend: Literal["rapidocr"] = "rapidocr"
    """Local OCR engine. RapidOCR (ONNX Runtime) is the current best
    lightweight option - PaddleOCR's models without PaddlePaddle/PyTorch."""

    provider: str | None = None
    """Provider for 'describe my screen'. None uses llm.default - point this
    at a vision-capable provider (e.g. gemini, openai) if the default is a
    text-only local model."""

    max_pdf_pages: int = Field(default=50, ge=1)
    """Cap on pages read by PDF text extraction."""


class SpotifySettings(BaseModel):
    """Spotify integration. Secrets (client id/secret + OAuth refresh token)
    live in the encrypted secret store under these env-var names, never here."""

    redirect_uri: str = "http://127.0.0.1:8765/callback"
    market: str = "US"
    client_id_env: str = "SPOTIFY_CLIENT_ID"
    client_secret_env: str = "SPOTIFY_CLIENT_SECRET"
    refresh_token_env: str = "SPOTIFY_REFRESH_TOKEN"


class GoogleCalendarSettings(BaseModel):
    """Google Calendar integration. Secrets (OAuth client id/secret + refresh
    token) live in the encrypted secret store under these env-var names."""

    redirect_uri: str = "http://127.0.0.1:8766/callback"
    calendar_id: str = "primary"
    max_results: int = 10
    timezone: str = ""  # empty -> the machine's local timezone
    client_id_env: str = "GOOGLE_CLIENT_ID"
    client_secret_env: str = "GOOGLE_CLIENT_SECRET"
    refresh_token_env: str = "GOOGLE_CALENDAR_REFRESH_TOKEN"


class IntegrationsSettings(BaseModel):
    """The ``integrations`` configuration section (third-party services)."""

    spotify: SpotifySettings = Field(default_factory=SpotifySettings)
    google_calendar: GoogleCalendarSettings = Field(default_factory=GoogleCalendarSettings)


class WebSettings(BaseModel):
    """The ``web`` configuration section (search, downloads, browser, research)."""

    downloads_dir: Path = Path("downloads")
    """Designated downloads folder; saving outside it requires confirmation."""

    search_max_results: int = Field(default=8, ge=1)
    research_max_sources: int = Field(default=4, ge=1)
    research_provider: str | None = None  # LLM for synthesis (None = llm.default)
    youtube_max_results: int = Field(default=5, ge=1)
    browser_headless: bool = True


class VoiceSettings(BaseModel):
    """The ``voice`` configuration section (push-to-talk STT/TTS loop)."""

    # Speech-to-text (local Whisper via faster-whisper / CTranslate2).
    stt_model: str = "base"           # tiny | base | small | medium | large-v3 | distil-*
    stt_realtime_model: str = "tiny"
    """Model for live partial transcripts in streaming mode. Runs continuously
    while you speak, so keep it small - the final transcript still uses
    ``stt_model``. Using one big model for both saturates a CPU."""
    stt_device: str = "cpu"           # cpu | cuda (cuda needs the CUDA/cuBLAS runtime)
    stt_compute_type: str = "int8"    # int8 (CPU) | float16 (GPU)
    stt_language: str | None = None   # None = auto-detect
    sample_rate: int = Field(default=16000, ge=8000)  # Whisper expects 16 kHz

    push_to_talk_key: str = "space"   # hold to record
    min_audio_seconds: float = Field(default=0.3, gt=0)  # ignore accidental taps

    # Text-to-speech (Cartesia).
    tts_model: str = "sonic-2"
    tts_voice_id: str = "694f9389-aac1-45b6-b726-9d9369183238"  # a public Cartesia voice
    tts_sample_rate: int = Field(default=44100, ge=8000)
    tts_api_key_env: str = "CARTESIA_API_KEY"

    # Prosody (streaming TTS). speed works on sonic-2; emotion/volume need
    # a sonic-3 / sonic-3.5 model (leave emotion blank on sonic-2).
    tts_speed: Literal["slow", "normal", "fast"] = "normal"
    tts_emotion: str | None = None    # e.g. "content", "excited", "calm" (sonic-3+)
    tts_volume: float | None = None   # generation_config volume (sonic-3+)

    provider: str | None = None       # LLM provider for voice (None = llm.default)
    max_reply_tokens: int = Field(default=512, ge=1)

    # --- Streaming mode (wake word -> VAD -> partial STT -> streaming TTS) ---
    mode: Literal["streaming", "simple"] = "streaming"
    """'streaming' = hands-free wake-word loop; 'simple' = Phase-10 push-to-talk.
    Streaming falls back to simple automatically if it can't initialize."""

    wake_words: tuple[str, ...] = ("jarvis", "computer", "atlas", "assistant")
    """Activation words. Only some are built into each engine - OpenWakeWord
    ships 'jarvis' (hey_jarvis); Porcupine has 'jarvis' and 'computer'.
    Others need a custom model and are logged inactive at startup."""

    wake_word_engine: Literal["openwakeword", "pvporcupine"] = "openwakeword"
    """Default 'openwakeword' needs no API key. 'pvporcupine' is optional
    (lower idle CPU) but needs a free PICOVOICE_ACCESS_KEY."""

    picovoice_key_env: str = "PICOVOICE_ACCESS_KEY"  # only for pvporcupine
    wake_word_sensitivity: float = Field(default=0.6, ge=0.0, le=1.0)

    silence_after_speech: float = Field(default=0.7, gt=0)
    """Seconds of silence (VAD) that end an utterance and stop recording."""

    follow_up_window: float = Field(default=6.0, ge=0.0)
    """Seconds after a reply during which you can speak a follow-up WITHOUT
    repeating the wake word. 0 disables (wake word required every turn)."""

    in_desktop: bool = True
    """Run the hands-free wake-word loop inside ``assistant desktop`` too.
    The mic is only processed locally (wake word + VAD + Whisper all run
    on-device); set false to keep the desktop app text-only."""

    barge_in: bool = True
    """Stop TTS playback immediately when the user starts talking. Requires
    an AEC backend; if none is available, barge-in disables itself (behaves
    like barge_in: false) rather than self-interrupting on speaker echo."""
    barge_in_aggressiveness: int = Field(default=2, ge=0, le=3)  # webrtcvad 0-3
    aec_stream_delay_ms: int = Field(default=60, ge=0)
    """Estimated speaker->mic round-trip delay fed to the echo canceller."""


class PluginSettings(BaseModel):
    """The ``plugins`` configuration section."""

    enabled: bool = True

    execute_timeout_seconds: float = Field(default=30.0, gt=0)
    """Hard per-call timeout; a hung plugin becomes an ERROR tool result."""

    max_tool_rounds: int = Field(default=5, ge=1)
    """Tool-call rounds per user turn before the model must answer in text."""

    disabled: tuple[str, ...] = ()
    """Plugin names discovered but not registered."""


class MemorySettings(BaseModel):
    """The ``memory`` configuration section (short-term conversation window)."""

    max_context_tokens: int = Field(default=8000, ge=256)
    """Estimated-token budget for the prompt window (summary + recent turns)."""

    min_recent_messages: int = Field(default=4, ge=1)
    """Never compact away the last N messages, regardless of budget."""

    summarize_on_overflow: bool = True
    """Summarize compacted turns with the LLM; plain fallback text if False."""

    summary_max_tokens: int = Field(default=512, ge=64)
    """Output cap for the summarization call."""

    long_term: LongTermMemorySettings = Field(default_factory=LongTermMemorySettings)


class AppSettings(BaseSettings):
    """Root settings object, injected everywhere via the container."""

    # No env_file here: load_settings() exports .env into os.environ instead.
    # A dotenv source + extra="forbid" would reject unrelated .env entries
    # (provider API keys), and we want forbid to keep catching YAML typos.
    model_config = SettingsConfigDict(
        env_prefix="ASSISTANT_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    app_name: str = "Atlas"
    profile: str = "default"
    debug: bool = False
    data_dir: Path = Path("data")
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    user: UserSettings = Field(default_factory=UserSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    plugins: PluginSettings = Field(default_factory=PluginSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    automation: AutomationSettings = Field(default_factory=AutomationSettings)
    vision: VisionSettings = Field(default_factory=VisionSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    integrations: IntegrationsSettings = Field(default_factory=IntegrationsSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Order defines priority (first wins). The YAML layer sits below
        # env vars so `ASSISTANT_DEBUG=true` beats any profile value.
        # dotenv_settings is intentionally omitted - see model_config.
        return (
            init_settings,
            env_settings,
            _YamlLayerSource(settings_cls),
            file_secret_settings,
        )


class _YamlLayerSource(PydanticBaseSettingsSource):
    """Settings source fed from the merged YAML document in :data:`_yaml_layer`."""

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        data = _yaml_layer.get() or {}
        return data.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        return dict(_yaml_layer.get() or {})


def load_settings(
    profile: str | None = None,
    config_path: Path | None = None,
    **overrides: Any,
) -> AppSettings:
    """Load, merge, and validate settings for the given profile.

    Args:
        profile: Profile name to select. Falls back to ``ASSISTANT_PROFILE``,
            then the file's ``active_profile`` key, then ``"default"``.
        config_path: YAML file location. Defaults to ``ASSISTANT_CONFIG_FILE``
            or ``config/config.yaml``. A missing file is not an error - Atlas
            runs on defaults + environment.
        **overrides: Highest-priority field overrides (used for CLI flags).

    Raises:
        ConfigurationError: On unreadable/malformed YAML, an unknown profile,
            or values that fail validation.
    """
    # Export .env into the process environment (existing variables win).
    # Provider API keys (api_key_env) are resolved via os.environ and would
    # otherwise never see values the user put in .env. The explicit path
    # keeps resolution cwd-relative, like every other project file.
    load_dotenv(dotenv_path=Path(".env"), override=False)

    path = config_path or Path(os.environ.get("ASSISTANT_CONFIG_FILE", str(DEFAULT_CONFIG_PATH)))
    document = _read_config_file(path)

    selected = (
        profile
        or os.environ.get("ASSISTANT_PROFILE")
        or str(document.get("active_profile") or "")
        or "default"
    )
    merged = _merge_profile(document, selected, source=path)
    merged["profile"] = selected

    token = _yaml_layer.set(merged)
    try:
        return AppSettings(**overrides)
    except ValidationError as exc:
        raise ConfigurationError(
            f"invalid configuration for profile {selected!r} (from {path}): {exc}"
        ) from exc
    finally:
        _yaml_layer.reset(token)


def _read_config_file(path: Path) -> dict[str, Any]:
    """Parse the YAML config file into a mapping; ``{}`` if the file is absent."""
    if not path.exists():
        return {}
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigurationError(f"cannot read config file {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"config file {path} is not valid YAML: {exc}") from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigurationError(f"config file {path} must contain a mapping at the top level")
    return loaded


def _merge_profile(document: dict[str, Any], profile: str, *, source: Path) -> dict[str, Any]:
    """Deep-merge the named profile over the ``defaults`` section."""
    defaults = document.get("defaults") or {}
    profiles = document.get("profiles") or {}
    if not isinstance(defaults, dict):
        raise ConfigurationError(f"'defaults' in {source} must be a mapping")
    if not isinstance(profiles, dict):
        raise ConfigurationError(f"'profiles' in {source} must be a mapping of name -> overrides")

    if profile not in profiles:
        if profile != "default":
            available = ", ".join(sorted(profiles)) or "(none defined)"
            raise ConfigurationError(
                f"unknown profile {profile!r} in {source}; available profiles: {available}"
            )
        overlay: dict[str, Any] = {}
    else:
        overlay = profiles[profile] or {}
        if not isinstance(overlay, dict):
            raise ConfigurationError(f"profile {profile!r} in {source} must be a mapping")

    return _deep_merge(defaults, overlay)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return a new dict with ``override`` recursively merged over ``base``."""
    merged = dict(base)
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(value, dict) and isinstance(existing, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged
