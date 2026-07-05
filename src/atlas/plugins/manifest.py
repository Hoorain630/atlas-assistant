"""Declarative plugin contract (``plugin.yaml``) and its validation model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.core.errors import PluginError

MANIFEST_FILENAME = "plugin.yaml"


class PluginManifest(BaseModel):
    """Identity, capabilities, and requirements a plugin declares up front.

    The manifest is the entire contract between a plugin and the platform:
    anything not declared here (permissions, capabilities, topics) will be
    denied at runtime in later phases.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$", description="Unique plugin identifier")
    name: str = Field(min_length=1, description="Human-readable display name")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+", description="Plugin SemVer")
    sdk_version: str = Field(default="0.1", description="Atlas plugin SDK version range")
    description: str = ""
    entry_point: str = Field(
        pattern=r"^[\w.]+:[\w.]+$",
        description="'module:attribute' imported when the plugin loads (Phase 2)",
    )
    permissions: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)


def read_manifest(path: Path) -> PluginManifest:
    """Load and validate a ``plugin.yaml`` file.

    Raises:
        PluginError: If the file is unreadable, malformed, or fails validation.
    """
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PluginError(f"Cannot read plugin manifest {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise PluginError(f"Plugin manifest {path} must be a YAML mapping")
    try:
        return PluginManifest.model_validate(raw)
    except ValidationError as exc:
        raise PluginError(f"Invalid plugin manifest {path}:\n{exc}") from exc
