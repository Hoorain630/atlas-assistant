"""File operations plugin: search, move, copy, rename, delete, mkdir, open.

Mixed risk: ``search`` is read-only (safe); ``move``/``copy``/``rename``/
``mkdir``/``open`` modify the filesystem (confirm); ``delete`` always
requires confirmation (dangerous), no exceptions. ``metadata.risk`` is
``dangerous`` so the registry fails closed if ``risk_for`` is ever skipped.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from assistant.automation import file_ops as ops
from assistant.automation.executor import CommandRunner, get_system_executor
from assistant.plugins.api import Plugin, PluginMetadata, PluginServices, Risk
from assistant.plugins.builtin._automation_base import AutomationPlugin, require_str

_CONFIRM_ACTIONS = {"move", "copy", "rename", "mkdir", "open"}


class FileOpsPlugin(AutomationPlugin):
    """Read-only search plus confirmed file mutations and confirmed deletes."""

    metadata = PluginMetadata(
        name="file_ops",
        description=(
            "Work with files and folders. Actions: 'search' (root, pattern "
            "glob like '*.pdf' - read-only); 'move' (source, destination); "
            "'copy' (source, destination); 'rename' (source, new_name); "
            "'delete' (path, recursive for non-empty folders); 'mkdir' "
            "(path); 'open' (path, opens in the default app). Deleting and "
            "any change always ask the user to confirm first."
        ),
        permissions=("system.files",),
        risk="dangerous",  # fail-closed default; risk_for narrows per action
    )

    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["search", "move", "copy", "rename", "delete", "mkdir", "open"],
            },
            "root": {"type": "string", "description": "Directory to search under ('search')."},
            "pattern": {"type": "string", "description": "Glob pattern ('search'), e.g. '*.txt'."},
            "source": {"type": "string", "description": "Source path ('move'/'copy'/'rename')."},
            "destination": {"type": "string", "description": "Target path ('move'/'copy')."},
            "new_name": {"type": "string", "description": "New file name ('rename')."},
            "path": {"type": "string", "description": "Path ('delete'/'mkdir'/'open')."},
            "recursive": {"type": "boolean", "description": "Delete non-empty folders ('delete')."},
        },
        "required": ["action"],
        "additionalProperties": False,
    }

    def __init__(self, runner: CommandRunner, *, search_max_results: int) -> None:
        super().__init__(runner)
        self._search_max = search_max_results

    def risk_for(self, arguments: Mapping[str, Any]) -> Risk:
        action = str(arguments.get("action", ""))
        if action == "search":
            return "safe"
        if action == "delete":
            return "dangerous"
        if action in _CONFIRM_ACTIONS:
            return "confirm"
        return "dangerous"  # unknown action -> fail closed

    async def _dispatch(self, arguments: Mapping[str, Any]) -> str:
        action = str(arguments.get("action", ""))
        if action == "search":
            return await self._search(arguments)
        if action == "move":
            src, dst = require_str(arguments, "source"), require_str(arguments, "destination")
            return await self._runner.run(lambda: ops.move_path(src, dst))
        if action == "copy":
            src, dst = require_str(arguments, "source"), require_str(arguments, "destination")
            return await self._runner.run(lambda: ops.copy_path(src, dst))
        if action == "rename":
            src, new = require_str(arguments, "source"), require_str(arguments, "new_name")
            return await self._runner.run(lambda: ops.rename_path(src, new))
        if action == "delete":
            path = require_str(arguments, "path")
            recursive = bool(arguments.get("recursive", False))
            return await self._runner.run(lambda: ops.delete_path(path, recursive=recursive))
        if action == "mkdir":
            path = require_str(arguments, "path")
            return await self._runner.run(lambda: ops.create_folder(path))
        if action == "open":
            path = require_str(arguments, "path")
            return await self._runner.run(lambda: ops.open_document(path))
        return "ERROR: unknown file action"

    async def _search(self, arguments: Mapping[str, Any]) -> str:
        root = require_str(arguments, "root")
        pattern = str(arguments.get("pattern") or "*")
        results = await self._runner.run(
            lambda: ops.search_files(root, pattern, max_results=self._search_max)
        )
        if not results:
            return f"No files matching '{pattern}' under {root}."
        listing = "\n".join(f"- {path}" for path in results)
        capped = " (capped)" if len(results) >= self._search_max else ""
        return f"Found {len(results)} match(es){capped}:\n{listing}"


def create_plugin(services: PluginServices) -> Plugin:
    return FileOpsPlugin(
        get_system_executor(),
        search_max_results=services.settings.automation.files.search_max_results,
    )
