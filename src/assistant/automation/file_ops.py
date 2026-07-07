"""File-system operations for the files plugin.

Pure stdlib (``pathlib``/``shutil``/``os.startfile``) - no backend needed.
Destructive operations (delete, move, rename) refuse drive roots and the
Windows system directory as defense-in-depth *beneath* the confirmation
gate: even an approved call cannot wipe ``C:\\`` or ``C:\\Windows``.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from assistant.automation.errors import AutomationError


def _windows_dir() -> Path:
    # os.environ is case-insensitive on Windows; SYSTEMROOT == SystemRoot.
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")).resolve()


def _guard_destructive(target: Path, action: str) -> Path:
    """Reject catastrophic targets for a destructive *action*; return resolved path."""
    resolved = target.resolve()
    if resolved.parent == resolved:
        raise AutomationError(
            f"refusing to {action} a drive root ({resolved})", kind="permission_denied"
        )
    windows = _windows_dir()
    inside_windows = resolved == windows or resolved.is_relative_to(windows)
    is_ancestor = windows.is_relative_to(resolved)
    if inside_windows or is_ancestor:
        raise AutomationError(
            f"refusing to {action} the Windows system directory ({resolved})",
            kind="permission_denied",
        )
    return resolved


def _existing(path_str: str) -> Path:
    path = Path(path_str).expanduser()
    if not path.exists():
        raise AutomationError(f"path not found: {path_str}", kind="not_found")
    return path


def search_files(root: str, pattern: str, *, max_results: int) -> list[str]:
    """Recursively find paths under *root* matching the glob *pattern*."""
    base = Path(root).expanduser()
    if not base.exists():
        raise AutomationError(f"search root not found: {root}", kind="not_found")
    if not base.is_dir():
        raise AutomationError(f"search root is not a directory: {root}", kind="invalid_input")
    results: list[str] = []
    try:
        for match in base.rglob(pattern):
            results.append(str(match))
            if len(results) >= max_results:
                break
    except PermissionError as exc:
        raise AutomationError(
            f"permission denied searching {root}", kind="permission_denied"
        ) from exc
    except OSError as exc:
        raise AutomationError(f"could not search {root}: {exc}") from exc
    return results


def move_path(source: str, destination: str) -> str:
    src = _existing(source)
    _guard_destructive(src, "move")
    dst = Path(destination).expanduser()
    try:
        shutil.move(str(src), str(dst))
    except PermissionError as exc:
        raise AutomationError(
            f"permission denied moving {source}", kind="permission_denied"
        ) from exc
    except (OSError, shutil.Error) as exc:
        raise AutomationError(f"could not move {source} to {destination}: {exc}") from exc
    return f"moved '{src.name}' to '{dst}'"


def copy_path(source: str, destination: str) -> str:
    src = _existing(source)
    dst = Path(destination).expanduser()
    _guard_destructive(dst, "copy onto")
    try:
        if src.is_dir():
            shutil.copytree(str(src), str(dst))
        else:
            shutil.copy2(str(src), str(dst))
    except PermissionError as exc:
        raise AutomationError(
            f"permission denied copying {source}", kind="permission_denied"
        ) from exc
    except (OSError, shutil.Error) as exc:
        raise AutomationError(f"could not copy {source} to {destination}: {exc}") from exc
    return f"copied '{src.name}' to '{dst}'"


def rename_path(source: str, new_name: str) -> str:
    src = _existing(source)
    _guard_destructive(src, "rename")
    if "/" in new_name or "\\" in new_name:
        raise AutomationError("new name must not contain path separators", kind="invalid_input")
    dst = src.with_name(new_name)
    if dst.exists():
        raise AutomationError(f"'{new_name}' already exists", kind="invalid_input")
    try:
        src.rename(dst)
    except PermissionError as exc:
        raise AutomationError(
            f"permission denied renaming {source}", kind="permission_denied"
        ) from exc
    except OSError as exc:
        raise AutomationError(f"could not rename {source}: {exc}") from exc
    return f"renamed '{src.name}' to '{new_name}'"


def delete_path(path: str, *, recursive: bool = False) -> str:
    target = _existing(path)
    resolved = _guard_destructive(target, "delete")
    try:
        if resolved.is_dir():
            if recursive:
                shutil.rmtree(str(resolved))
            else:
                resolved.rmdir()  # fails if not empty - safer default
        else:
            resolved.unlink()
    except OSError as exc:
        if isinstance(exc, PermissionError):
            raise AutomationError(
                f"permission denied deleting {path}", kind="permission_denied"
            ) from exc
        raise AutomationError(f"could not delete {path}: {exc}") from exc
    return f"deleted '{resolved}'"


def create_folder(path: str) -> str:
    target = Path(path).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise AutomationError(f"'{path}' already exists", kind="invalid_input") from exc
    except PermissionError as exc:
        raise AutomationError(
            f"permission denied creating {path}", kind="permission_denied"
        ) from exc
    except OSError as exc:
        raise AutomationError(f"could not create folder {path}: {exc}") from exc
    return f"created folder '{target}'"


def open_document(path: str) -> str:
    target = _existing(path)
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        raise AutomationError("opening documents requires Windows", kind="unsupported")
    try:
        startfile(str(target))
    except OSError as exc:
        raise AutomationError(f"could not open {path}: {exc}") from exc
    return f"opened '{target.name}'"
