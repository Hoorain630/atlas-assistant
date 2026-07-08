"""File download plugin - confirmation-gated outside the downloads folder."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from assistant.plugins.api import Plugin, PluginMetadata, PluginServices, Risk
from assistant.plugins.builtin._web_base import WebPlugin, require_str
from assistant.web.download import download_file, within_directory


class DownloadPlugin(WebPlugin):
    metadata = PluginMetadata(
        name="download",
        description=(
            "Download a file from an http(s) URL. Saves to the downloads folder by "
            "default; pass 'filename' to name it, or 'destination' for a full path. "
            "Saving outside the downloads folder asks the user to confirm first."
        ),
        permissions=("network", "system.files"),
        risk="dangerous",  # fail-closed default; risk_for narrows to safe inside downloads
    )
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "url": {"type": "string"},
            "filename": {"type": "string"},
            "destination": {"type": "string", "description": "Full path to save to (optional)."},
        },
        "required": ["url"],
        "additionalProperties": False,
    }

    def __init__(self, downloads_dir: Path) -> None:
        self._downloads = downloads_dir.expanduser().resolve()

    def risk_for(self, arguments: Mapping[str, Any]) -> Risk:
        # Inside the designated downloads folder -> safe; anywhere else -> confirm.
        return "safe" if within_directory(self._resolve(arguments), self._downloads) else "confirm"

    async def _run(self, arguments: Mapping[str, Any]) -> str:
        require_str(arguments, "url")
        destination = self._resolve(arguments)
        result = await download_file(arguments["url"].strip(), destination)
        kib = result.bytes_written / 1024
        return f"Downloaded {kib:,.1f} KiB to {result.path}"

    def _resolve(self, arguments: Mapping[str, Any]) -> Path:
        url = str(arguments.get("url", ""))
        filename = str(arguments.get("filename") or _basename(url) or "download")
        destination = arguments.get("destination")
        if destination:
            path = Path(str(destination)).expanduser()
            return path / filename if path.suffix == "" else path
        return self._downloads / filename


def _basename(url: str) -> str:
    name = Path(unquote(urlparse(url).path)).name
    return name


def create_plugin(services: PluginServices) -> Plugin:
    return DownloadPlugin(services.settings.web.downloads_dir)
