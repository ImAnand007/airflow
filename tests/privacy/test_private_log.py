from __future__ import annotations

import json
import os
import stat
import threading
from pathlib import Path

import pytest

from runtime import privatelog


def symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_append_writes_json_and_creates_missing_directories(tmp_path):
    path = tmp_path / "nested" / "logs" / "session.jsonl"

    privatelog.append_jsonl(str(path), {"i": 1, "text": "hola"})

    assert json.loads(path.read_text(encoding="utf-8")) == {"i": 1, "text": "hola"}
    assert (tmp_path / "nested").is_dir() and (tmp_path / "nested" / "logs").is_dir()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_new_log_and_directories_are_owner_only(tmp_path):
    path = tmp_path / "nested" / "logs" / "session.jsonl"

    privatelog.append_jsonl(str(path), {"i": 1})

    assert mode_of(path) == 0o600
    assert mode_of(tmp_path / "nested") == 0o700
    assert mode_of(tmp_path / "nested" / "logs") == 0o700


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_existing_log_is_tightened_to_owner_only_after_checks(tmp_path):
    path = tmp_path / "session.jsonl"
    path.write_text('{"old": true}\n', encoding="utf-8")
    path.chmod(0o666)

    privatelog.append_jsonl(str(path), {"i": 2})

    assert mode_of(path) == 0o600
    assert path.read_text(encoding="utf-8").splitlines() == ['{"old": true}', '{"i": 2}']


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_existing_log_directory_mode_is_not_changed(tmp_path):
    folder = tmp_path / "logs"
    folder.mkdir()
    folder.chmod(0o755)
    path = folder / "session.jsonl"

    privatelog.append_jsonl(str(path), {"i": 1})

    assert mode_of(folder) == 0o755
    assert mode_of(path) == 0o600


def test_symlink_log_directory_is_rejected(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    symlink_or_skip(link, real)

    privatelog.append_jsonl(str(link / "session.jsonl"), {"secret": "private-value"})

    assert link.is_symlink()
    assert list(real.iterdir()) == []


def test_symlink_ancestor_directory_still_allows_the_log(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    symlink_or_skip(link, real)

    privatelog.append_jsonl(str(link / "logs" / "session.jsonl"), {"i": 1})

    assert json.loads((real / "logs" / "session.jsonl").read_text(encoding="utf-8")) == {"i": 1}


def test_symlink_log_file_is_rejected_without_touching_target(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("safe\n", encoding="utf-8")
    target.chmod(0o644)
    link = tmp_path / "session.jsonl"
    symlink_or_skip(link, target)

    privatelog.append_jsonl(str(link), {"secret": "private-value"})

    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "safe\n"
    if os.name == "posix":
        assert mode_of(target) == 0o644


def test_hardlinked_log_file_is_rejected_without_writing_or_changing_mode(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("safe\n", encoding="utf-8")
    target.chmod(0o644)
    hardlink = tmp_path / "session.jsonl"
    try:
        os.link(target, hardlink)
    except (OSError, NotImplementedError):
        pytest.skip("hardlinks are unavailable")

    privatelog.append_jsonl(str(hardlink), {"secret": "private-value"})

    assert target.read_text(encoding="utf-8") == "safe\n"
    if os.name == "posix":
        assert mode_of(target) == 0o644
    assert target.stat().st_nlink == 2


def test_fifo_log_file_is_rejected_without_blocking(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFOs are unavailable")
    fifo = tmp_path / "session.jsonl"
    os.mkfifo(fifo)
    finished = []

    def append() -> None:
        privatelog.append_jsonl(str(fifo), {"i": 1})
        finished.append(True)

    worker = threading.Thread(target=append, daemon=True)
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert finished == [True]
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)


def test_foreign_owned_log_file_is_rejected_without_writing_or_changing_mode(tmp_path, monkeypatch):
    if not hasattr(os, "getuid"):
        pytest.skip("file ownership is unavailable")
    path = tmp_path / "session.jsonl"
    path.write_text("safe\n", encoding="utf-8")
    path.chmod(0o644)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(path).st_uid + 1)

    privatelog.append_jsonl(str(path), {"secret": "private-value"})

    assert path.read_text(encoding="utf-8") == "safe\n"
    assert mode_of(path) == 0o644


def test_serialization_failure_is_silent_and_writes_nothing(tmp_path, capsys):
    path = tmp_path / "logs" / "session.jsonl"

    privatelog.append_jsonl(str(path), {"secret": "private-value", "bad": object()})

    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""
    assert not path.exists() and not path.parent.exists()


def test_filesystem_failure_does_not_print_private_data(tmp_path, capsys):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory\n", encoding="utf-8")

    privatelog.append_jsonl(str(blocker / "session.jsonl"), {"secret": "private-value"})

    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""
    assert blocker.read_text(encoding="utf-8") == "not a directory\n"


def test_rotation_keeps_the_newest_rows_and_bounded_backups(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "2")
    path = tmp_path / "session.jsonl"

    for index in range(8):
        privatelog.append_jsonl(str(path), {"i": index, "pad": "x" * 40})

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    first = [json.loads(line) for line in (tmp_path / "session.jsonl.1").read_text(encoding="utf-8").splitlines()]
    second = [json.loads(line) for line in (tmp_path / "session.jsonl.2").read_text(encoding="utf-8").splitlines()]
    assert [row["i"] for row in rows] == [6, 7]
    assert [row["i"] for row in first] == [4, 5]
    assert [row["i"] for row in second] == [2, 3]
    assert not (tmp_path / "session.jsonl.3").exists()


def test_rotation_does_not_follow_a_symlink_backup(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "2")
    path = tmp_path / "session.jsonl"
    path.write_text("old\n" * 30, encoding="utf-8")
    victim = tmp_path / "victim.txt"
    victim.write_text("safe\n", encoding="utf-8")
    backup = tmp_path / "session.jsonl.1"
    symlink_or_skip(backup, victim)

    privatelog.append_jsonl(str(path), {"i": 1, "pad": "x" * 40})

    assert backup.is_symlink()
    assert victim.read_text(encoding="utf-8") == "safe\n"
    assert path.read_text(encoding="utf-8") == "old\n" * 30


def test_rotation_of_a_fifo_backup_does_not_block(tmp_path, monkeypatch):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFOs are unavailable")
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "1")
    path = tmp_path / "session.jsonl"
    path.write_text("old\n" * 30, encoding="utf-8")
    backup = tmp_path / "session.jsonl.1"
    os.mkfifo(backup)
    finished = []

    def append() -> None:
        privatelog.append_jsonl(str(path), {"i": 1, "pad": "x" * 40})
        finished.append(True)

    worker = threading.Thread(target=append, daemon=True)
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert finished == [True]
    assert stat.S_ISFIFO(os.lstat(backup).st_mode)
    assert path.read_text(encoding="utf-8") == "old\n" * 30


def test_stale_rotation_cleanup_leaves_unsafe_entries_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "1")
    path = tmp_path / "session.jsonl"
    path.write_text("old\n" * 30, encoding="utf-8")
    victim = tmp_path / "victim.txt"
    victim.write_text("safe\n", encoding="utf-8")
    stale_link = tmp_path / "session.jsonl.5"
    symlink_or_skip(stale_link, victim)
    stale_hardlink = tmp_path / "session.jsonl.6"
    try:
        os.link(victim, stale_hardlink)
    except (OSError, NotImplementedError):
        stale_hardlink = None

    privatelog.append_jsonl(str(path), {"i": 1, "pad": "x" * 40})

    assert stale_link.is_symlink()
    assert victim.read_text(encoding="utf-8") == "safe\n"
    if stale_hardlink is not None:
        assert stale_hardlink.exists()
    assert path.exists()


def test_usage_log_uses_private_append_and_rejects_symlinks(tmp_path, monkeypatch):
    from runtime.usage_log import write_usage

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    path = tmp_path / "usage.jsonl"
    write_usage(str(path), {"t": 1.0, "provider": "fake"})
    target = tmp_path / "target.txt"
    target.write_text("safe\n", encoding="utf-8")
    link = tmp_path / "linked-usage.jsonl"
    symlink_or_skip(link, target)

    write_usage(str(link), {"secret": "private-value"})

    assert json.loads(path.read_text(encoding="utf-8")) == {"t": 1.0, "provider": "fake"}
    assert target.read_text(encoding="utf-8") == "safe\n"
    if os.name == "posix":
        assert mode_of(path) == 0o600
