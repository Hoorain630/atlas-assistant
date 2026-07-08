"""Comment-preserving edits to ``config/config.yaml`` for the Settings screen.

Uses ruamel.yaml round-tripping so the hand-maintained config (with its
comments and ordering) survives UI edits. Changes are written to the
``defaults`` section (the base every profile inherits) and take effect on the
next launch. Reserved for the desktop app; the CLI never edits config.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class ConfigEditor:
    """Load, mutate, and save ``config.yaml`` while preserving comments."""

    def __init__(self, path: Path) -> None:
        from ruamel.yaml import YAML

        self._path = path
        self._yaml = YAML()
        self._yaml.preserve_quotes = True
        self._yaml.indent(mapping=2, sequence=4, offset=2)
        self._doc: Any = self._load()

    def _load(self) -> Any:
        from ruamel.yaml.comments import CommentedMap

        if self._path.exists():
            loaded = self._yaml.load(self._path.read_text(encoding="utf-8"))
            return loaded if loaded is not None else CommentedMap()
        return CommentedMap()

    def _defaults(self) -> Any:
        from ruamel.yaml.comments import CommentedMap

        return self._doc.setdefault("defaults", CommentedMap())

    def _section(self, name: str) -> Any:
        from ruamel.yaml.comments import CommentedMap

        return self._defaults().setdefault(name, CommentedMap())

    # -- reads ---------------------------------------------------------------

    def profiles(self) -> list[str]:
        """Names under the ``profiles:`` section (always includes 'default')."""
        section = self._doc.get("profiles")
        names = list(section.keys()) if hasattr(section, "keys") else []
        if "default" not in names:
            names.insert(0, "default")
        return names

    def active_profile(self) -> str:
        return str(self._doc.get("active_profile") or "default")

    # -- writes (applied on save) --------------------------------------------

    def set_active_profile(self, name: str) -> None:
        self._doc["active_profile"] = name

    def set_default_provider(self, name: str) -> None:
        self._section("llm")["default"] = name

    def set_provider_model(self, provider: str, model: str) -> None:
        from ruamel.yaml.comments import CommentedMap

        providers = self._section("llm").setdefault("providers", CommentedMap())
        providers.setdefault(provider, CommentedMap())["model"] = model

    def set_plugins_disabled(self, disabled: list[str]) -> None:
        self._section("plugins")["disabled"] = list(disabled)

    def save(self) -> None:
        with self._path.open("w", encoding="utf-8") as handle:
            self._yaml.dump(self._doc, handle)
