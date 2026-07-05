"""Typed, validated settings models for every configuration domain.

Rules:
    * ``extra="forbid"`` everywhere — a typo in YAML is a startup error,
      not a silently ignored key.
    * No secrets. Secret values are resolved from the environment at the
      point of use (later phases), never stored in settings objects.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AppSettings(BaseModel):
    """Application identity and runtime environment."""

    model_config = ConfigDict(extra="forbid")

    name: str = "Atlas"
    environment: Literal["development", "production"] = "development"


class LoggingSettings(BaseModel):
    """Logging destinations, level, and rotation policy."""

    model_config = ConfigDict(extra="forbid")

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    directory: Path = Path("logs")
    console: bool = True
    file: bool = True
    structured_file: bool = True
    max_bytes: int = Field(default=5_242_880, ge=1024)
    backup_count: int = Field(default=5, ge=0)


class EventBusSettings(BaseModel):
    """Event bus behavior."""

    model_config = ConfigDict(extra="forbid")

    error_topic: str = "system.error"


class PluginSettings(BaseModel):
    """Plugin discovery and loading policy."""

    model_config = ConfigDict(extra="forbid")

    directories: list[Path] = Field(default_factory=lambda: [Path("plugins")])
    autoload: bool = False


class DatabaseSettings(BaseModel):
    """Local SQLite database location."""

    model_config = ConfigDict(extra="forbid")

    path: Path = Path("data/atlas.db")


class RuntimeSettings(BaseModel):
    """Runtime & execution core behavior."""

    model_config = ConfigDict(extra="forbid")

    confirmation_provider: Literal["deny", "cli"] = "deny"
    """Confirmation surface: 'deny' (headless fail-closed default) or 'cli'
    (console prompt, for development/testing). Voice/GUI providers register
    programmatically in later phases."""

    confirmation_timeout_seconds: float = Field(default=60.0, gt=0)
    execution_timeout_seconds: float = Field(default=30.0, gt=0)
    policy_file: Path = Path("config/policies/rules.yaml")
    """Declarative policy rules (optional file; missing means no extra rules)."""


class AtlasSettings(BaseModel):
    """Root settings object assembled by :func:`atlas.config.loader.load_settings`."""

    model_config = ConfigDict(extra="forbid")

    app: AppSettings = Field(default_factory=AppSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    events: EventBusSettings = Field(default_factory=EventBusSettings)
    plugins: PluginSettings = Field(default_factory=PluginSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    runtime: RuntimeSettings = Field(default_factory=RuntimeSettings)
