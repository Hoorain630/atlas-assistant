"""Downloads-folder containment check + download plugin gating."""

from __future__ import annotations

from pathlib import Path

from assistant.plugins.builtin.download import DownloadPlugin
from assistant.web.download import within_directory


def test_within_directory(tmp_path: Path) -> None:
    base = tmp_path / "downloads"
    base.mkdir()
    assert within_directory(base / "file.zip", base) is True
    assert within_directory(base / "sub" / "file.zip", base) is True
    assert within_directory(tmp_path / "elsewhere" / "file.zip", base) is False


def test_download_risk_safe_inside_downloads(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    plugin = DownloadPlugin(downloads)
    # Default destination (downloads folder) -> safe.
    assert plugin.risk_for({"url": "https://x/file.zip"}) == "safe"
    assert plugin.risk_for({"url": "https://x/a", "filename": "b.txt"}) == "safe"


def test_download_risk_confirm_outside_downloads(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    plugin = DownloadPlugin(downloads)
    outside = str(tmp_path / "elsewhere" / "evil.exe")
    assert plugin.risk_for({"url": "https://x/f", "destination": outside}) == "confirm"


def test_download_resolves_filename_from_url(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    plugin = DownloadPlugin(downloads)
    dest = plugin._resolve({"url": "https://host/path/report%20final.pdf"})
    assert dest.name == "report final.pdf"
    assert dest.parent == downloads.resolve()
