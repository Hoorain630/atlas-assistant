"""file_ops facade tests against a real temporary filesystem."""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.automation import file_ops
from assistant.automation.errors import AutomationError


def test_search_finds_matching_files(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("y")
    (tmp_path / "c.log").write_text("z")

    results = file_ops.search_files(str(tmp_path), "*.txt", max_results=10)

    assert len(results) == 2
    assert all(r.endswith(".txt") for r in results)


def test_search_respects_max_results(tmp_path: Path) -> None:
    for i in range(5):
        (tmp_path / f"f{i}.txt").write_text("x")
    assert len(file_ops.search_files(str(tmp_path), "*.txt", max_results=3)) == 3


def test_search_missing_root_is_not_found() -> None:
    with pytest.raises(AutomationError) as exc:
        file_ops.search_files("Z:/does/not/exist", "*", max_results=10)
    assert exc.value.kind == "not_found"


def test_move_copy_rename_roundtrip(tmp_path: Path) -> None:
    src = tmp_path / "orig.txt"
    src.write_text("hello")

    file_ops.copy_path(str(src), str(tmp_path / "copy.txt"))
    assert (tmp_path / "copy.txt").read_text() == "hello"

    file_ops.rename_path(str(tmp_path / "copy.txt"), "renamed.txt")
    assert (tmp_path / "renamed.txt").exists()

    (tmp_path / "dest").mkdir()
    file_ops.move_path(str(src), str(tmp_path / "dest" / "orig.txt"))
    assert not src.exists()
    assert (tmp_path / "dest" / "orig.txt").read_text() == "hello"


def test_rename_rejects_path_separators(tmp_path: Path) -> None:
    src = tmp_path / "f.txt"
    src.write_text("x")
    with pytest.raises(AutomationError) as exc:
        file_ops.rename_path(str(src), "sub/evil.txt")
    assert exc.value.kind == "invalid_input"


def test_delete_file_and_empty_folder(tmp_path: Path) -> None:
    f = tmp_path / "gone.txt"
    f.write_text("x")
    file_ops.delete_path(str(f))
    assert not f.exists()

    empty = tmp_path / "emptydir"
    empty.mkdir()
    file_ops.delete_path(str(empty))
    assert not empty.exists()


def test_delete_nonempty_folder_needs_recursive(tmp_path: Path) -> None:
    folder = tmp_path / "full"
    folder.mkdir()
    (folder / "child.txt").write_text("x")

    with pytest.raises(AutomationError):
        file_ops.delete_path(str(folder), recursive=False)
    assert folder.exists()  # not deleted

    file_ops.delete_path(str(folder), recursive=True)
    assert not folder.exists()


def test_delete_missing_path_is_not_found() -> None:
    with pytest.raises(AutomationError) as exc:
        file_ops.delete_path("Z:/nope.txt")
    assert exc.value.kind == "not_found"


def test_guard_refuses_drive_root() -> None:
    with pytest.raises(AutomationError) as exc:
        file_ops._guard_destructive(Path("C:/"), "delete")
    assert exc.value.kind == "permission_denied"


def test_guard_refuses_windows_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_windows = tmp_path / "FakeWindows"
    fake_windows.mkdir()
    monkeypatch.setattr(file_ops, "_windows_dir", lambda: fake_windows.resolve())

    with pytest.raises(AutomationError) as exc:
        file_ops._guard_destructive(fake_windows / "system32", "delete")
    assert exc.value.kind == "permission_denied"


def test_create_folder(tmp_path: Path) -> None:
    file_ops.create_folder(str(tmp_path / "new" / "nested"))
    assert (tmp_path / "new" / "nested").is_dir()

    with pytest.raises(AutomationError) as exc:
        file_ops.create_folder(str(tmp_path / "new" / "nested"))  # already exists
    assert exc.value.kind == "invalid_input"
