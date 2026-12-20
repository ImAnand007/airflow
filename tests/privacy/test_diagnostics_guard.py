from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from runtime import privatelog
from runtime.usage_log import _create_trace_file, write_trace, write_usage


def symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")


@pytest.mark.parametrize("suffix", ["/./session.jsonl", "//./session.jsonl"])
def test_log_path_with_dot_segment_does_not_follow_a_symlink_directory(suffix: str, tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    symlink_or_skip(link, real)

    privatelog.append_jsonl(f"{link}{suffix}", {"secret": "private-value"})

    assert list(real.iterdir()) == []


def test_usage_log_path_with_dot_segment_does_not_follow_a_symlink_directory(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    symlink_or_skip(link, real)

    write_usage(f"{link}/./usage.jsonl", {"secret": "private-value"})

    assert list(real.iterdir()) == []


@pytest.mark.parametrize("suffix", ["/", "/.", "//."])
def test_trace_folder_symlink_with_trailing_separator_or_dot_is_rejected(suffix: str, tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    symlink_or_skip(link, target)

    trace_id = write_trace(f"{link}{suffix}", "request", "private")

    assert trace_id is None
    assert list(target.iterdir()) == []


def test_trace_creation_catches_encoding_failure_and_removes_created_file(tmp_path: Path) -> None:
    created = _create_trace_file(str(tmp_path), "bad-request.txt", "private\ud800text")

    assert created is False
    assert list(tmp_path.iterdir()) == []


def test_write_trace_returns_none_when_text_cannot_be_encoded(tmp_path: Path) -> None:
    trace_id = write_trace(str(tmp_path), "request", "private\ud800")

    assert trace_id is None
    assert list(tmp_path.iterdir()) == []


def test_trace_encoding_failure_keeps_existing_files(tmp_path: Path) -> None:
    existing = tmp_path / "existing-request.txt"
    existing.write_text("keep", encoding="utf-8")

    created = _create_trace_file(str(tmp_path), "bad-request.txt", "private\ud800")

    assert created is False
    assert [path.name for path in tmp_path.iterdir()] == [existing.name]
    assert existing.read_text(encoding="utf-8") == "keep"


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
def test_stale_rotation_removal_failure_keeps_current_append(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if os.geteuid() == 0:
        pytest.skip("directory permissions do not block root")

    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "1000")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "1")
    path = tmp_path / "session.jsonl"
    path.write_text('{"old": true}\n', encoding="utf-8")
    stale = tmp_path / "session.jsonl.5"
    stale.write_text('{"stale": true}\n', encoding="utf-8")
    tmp_path.chmod(0o500)
    try:
        privatelog.append_jsonl(str(path), {"i": 1})
    finally:
        tmp_path.chmod(0o700)

    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""
    assert stale.exists()
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1]) == {"i": 1}
