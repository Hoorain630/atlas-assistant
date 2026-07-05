"""Tests for the layered configuration loader and settings validation."""

from pathlib import Path

import pytest

from atlas.config.loader import load_settings
from atlas.config.settings import AtlasSettings
from atlas.core.errors import ConfigurationError


@pytest.fixture()
def config_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "default.yaml").write_text(
        "app:\n  name: Atlas\nlogging:\n  level: INFO\n", encoding="utf-8"
    )
    (directory / "development.yaml").write_text("logging:\n  level: DEBUG\n", encoding="utf-8")
    return directory


def test_defaults_load(config_dir: Path) -> None:
    settings = load_settings("production", config_dir, use_dotenv=False)
    assert settings.app.name == "Atlas"
    assert settings.app.environment == "production"
    assert settings.logging.level == "INFO"
    assert settings.database.path == Path("data/atlas.db")


def test_environment_yaml_overrides_default(config_dir: Path) -> None:
    settings = load_settings("development", config_dir, use_dotenv=False)
    assert settings.logging.level == "DEBUG"
    assert settings.app.environment == "development"


def test_env_var_overrides_yaml(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS__LOGGING__LEVEL", "ERROR")
    monkeypatch.setenv("ATLAS__PLUGINS__AUTOLOAD", "true")
    settings = load_settings("development", config_dir, use_dotenv=False)
    assert settings.logging.level == "ERROR"
    assert settings.plugins.autoload is True


def test_missing_default_yaml_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="Missing required"):
        load_settings("development", tmp_path / "nope", use_dotenv=False)


def test_unknown_key_rejected(config_dir: Path) -> None:
    (config_dir / "default.yaml").write_text("app:\n  namee: Oops\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="validation failed"):
        load_settings("development", config_dir, use_dotenv=False)


def test_malformed_yaml_raises(config_dir: Path) -> None:
    (config_dir / "default.yaml").write_text("app: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="Malformed YAML"):
        load_settings("development", config_dir, use_dotenv=False)


def test_non_mapping_yaml_raises(config_dir: Path) -> None:
    (config_dir / "default.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="YAML mapping"):
        load_settings("development", config_dir, use_dotenv=False)


def test_invalid_level_rejected() -> None:
    with pytest.raises(ValueError, match="logging"):
        AtlasSettings.model_validate({"logging": {"level": "LOUD"}})
