"""Layered configuration loading.

Resolution order (highest wins):
    1. Environment variables — ``ATLAS__SECTION__KEY=value``
    2. ``config/<environment>.yaml``  (environment from ``ATLAS_ENV``)
    3. ``config/default.yaml``

A ``.env`` file in the working directory is loaded first (without overriding
already-set process environment variables), so local development secrets and
overrides live outside version control.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import ValidationError

from atlas.config.settings import AtlasSettings
from atlas.core.errors import ConfigurationError
from atlas.utils.merge import deep_merge

_ENV_VAR = "ATLAS_ENV"
_CONFIG_DIR_VAR = "ATLAS_CONFIG_DIR"
_OVERRIDE_PREFIX = "ATLAS__"


def load_settings(
    environment: str | None = None,
    config_dir: Path | None = None,
    *,
    use_dotenv: bool = True,
) -> AtlasSettings:
    """Load, layer, and validate the Atlas configuration.

    Args:
        environment: Overrides ``ATLAS_ENV`` (defaults to ``development``).
        config_dir: Overrides ``ATLAS_CONFIG_DIR`` (defaults to ``./config``).
        use_dotenv: Load a local ``.env`` file into the process environment.

    Raises:
        ConfigurationError: On missing files, malformed YAML, or validation failure.
    """
    if use_dotenv:
        load_dotenv(override=False)

    env = environment or os.getenv(_ENV_VAR, "development")
    directory = config_dir or Path(os.getenv(_CONFIG_DIR_VAR, "config"))

    data = _read_yaml(directory / "default.yaml", required=True)
    env_file = directory / f"{env}.yaml"
    if env_file.exists():
        data = deep_merge(data, _read_yaml(env_file, required=False))
    data = deep_merge(data, _environment_overrides())
    data.setdefault("app", {})["environment"] = env

    try:
        return AtlasSettings.model_validate(data)
    except ValidationError as exc:
        raise ConfigurationError(f"Configuration validation failed:\n{exc}") from exc


def _read_yaml(path: Path, *, required: bool) -> dict[str, Any]:
    """Read a YAML mapping from ``path``; empty files yield an empty mapping."""
    if not path.exists():
        if required:
            raise ConfigurationError(f"Missing required configuration file: {path}")
        return {}
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Malformed YAML in {path}: {exc}") from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigurationError(f"{path} must contain a YAML mapping at the top level")
    return loaded


def _environment_overrides(environ: dict[str, str] | None = None) -> dict[str, Any]:
    """Convert ``ATLAS__SECTION__KEY`` environment variables to a nested dict.

    Values are parsed with YAML semantics so ``true``, ``5``, and plain
    strings all coerce naturally before pydantic validation.
    """
    source = environ if environ is not None else dict(os.environ)
    result: dict[str, Any] = {}
    for key, raw in source.items():
        if not key.startswith(_OVERRIDE_PREFIX):
            continue
        parts = [p.lower() for p in key[len(_OVERRIDE_PREFIX) :].split("__") if p]
        if not parts:
            continue
        try:
            value = yaml.safe_load(raw)
        except yaml.YAMLError:
            value = raw
        node = result
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    return result
