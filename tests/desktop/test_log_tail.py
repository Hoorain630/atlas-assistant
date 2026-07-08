"""Log tailing utilities."""

from __future__ import annotations

from pathlib import Path

from assistant.desktop.log_tail import LogTailer, newest_log, tail_lines


def test_tail_lines_returns_last_n(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
    assert tail_lines(path, 2) == ["d", "e"]


def test_tail_lines_missing_file(tmp_path: Path) -> None:
    assert tail_lines(tmp_path / "none.log", 5) == []


def test_tailer_start_then_incremental_poll(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_text("first\nsecond\n", encoding="utf-8")
    tailer = LogTailer(path)
    assert tailer.start() == ["first", "second"]
    assert tailer.poll() == []  # nothing new yet

    with path.open("a", encoding="utf-8") as handle:
        handle.write("third\n")
    assert tailer.poll() == ["third"]
    assert tailer.poll() == []


def test_tailer_holds_back_partial_lines(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_text("done\n", encoding="utf-8")
    tailer = LogTailer(path)
    tailer.start()
    with path.open("a", encoding="utf-8") as handle:
        handle.write("partial")  # no newline yet
    assert tailer.poll() == []
    with path.open("a", encoding="utf-8") as handle:
        handle.write("-rest\n")
    assert tailer.poll() == ["partial-rest"]


def test_newest_log_picks_latest(tmp_path: Path) -> None:
    (tmp_path / "assistant_2026-07-08.log").write_text("x", encoding="utf-8")
    (tmp_path / "assistant_2026-07-09.log").write_text("y", encoding="utf-8")
    newest = newest_log(tmp_path)
    assert newest is not None and newest.name == "assistant_2026-07-09.log"


def test_newest_log_none_when_empty(tmp_path: Path) -> None:
    assert newest_log(tmp_path) is None
