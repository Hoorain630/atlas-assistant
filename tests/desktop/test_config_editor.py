"""Comment-preserving config edits."""

from __future__ import annotations

from pathlib import Path

from assistant.core.config_editor import ConfigEditor

_BASE = """\
# Atlas configuration (top comment must survive edits)
active_profile: default
defaults:
  llm:
    default: anthropic  # inline comment
    providers:
      groq:
        model: llama-3.3
  plugins:
    disabled: []
profiles:
  default: {}
  dev:
    llm:
      default: gemini
"""


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(_BASE, encoding="utf-8")
    return path


def test_profiles_lists_default_plus_named(tmp_path: Path) -> None:
    editor = ConfigEditor(_config(tmp_path))
    assert editor.profiles() == ["default", "dev"]


def test_active_profile_default(tmp_path: Path) -> None:
    assert ConfigEditor(_config(tmp_path)).active_profile() == "default"


def test_edits_persist_and_preserve_comments(tmp_path: Path) -> None:
    path = _config(tmp_path)
    editor = ConfigEditor(path)
    editor.set_active_profile("dev")
    editor.set_default_provider("groq")
    editor.set_provider_model("groq", "llama-3.3-70b-new")
    editor.set_plugins_disabled(["shell", "power"])
    editor.save()

    text = path.read_text(encoding="utf-8")
    assert "# Atlas configuration" in text  # comment preserved
    assert "# inline comment" in text

    reloaded = ConfigEditor(path)
    assert reloaded.active_profile() == "dev"
    doc = reloaded._doc
    assert doc["defaults"]["llm"]["default"] == "groq"
    assert doc["defaults"]["llm"]["providers"]["groq"]["model"] == "llama-3.3-70b-new"
    assert list(doc["defaults"]["plugins"]["disabled"]) == ["power", "shell"] or list(
        doc["defaults"]["plugins"]["disabled"]
    ) == ["shell", "power"]


def test_missing_file_starts_empty(tmp_path: Path) -> None:
    editor = ConfigEditor(tmp_path / "nope.yaml")
    assert editor.profiles() == ["default"]
    editor.set_default_provider("groq")
    editor.save()
    assert (tmp_path / "nope.yaml").exists()
