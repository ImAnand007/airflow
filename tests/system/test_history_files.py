from __future__ import annotations

import os
import stat
import threading
from pathlib import Path

import pytest

from runtime.history import clear_decisions, decisions_path


def symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")


def test_clear_decisions_skips_a_symlink_log_and_leaves_its_target_alone(tmp_path):
    target = tmp_path / "victim.txt"
    target.write_text("keep\nkeep\n", encoding="utf-8")
    link = Path(decisions_path(str(tmp_path)))
    symlink_or_skip(link, target)

    entries = clear_decisions(str(tmp_path))

    assert entries == 0
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep\nkeep\n"


def test_clear_decisions_does_not_block_on_a_named_pipe(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFOs are unavailable")
    fifo = Path(decisions_path(str(tmp_path)))
    os.mkfifo(fifo)
    finished = []

    def clear() -> None:
        finished.append(clear_decisions(str(tmp_path)))

    worker = threading.Thread(target=clear, daemon=True)
    worker.start()
    worker.join(timeout=2)

    assert not worker.is_alive()
    assert finished == [0]
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)


def test_clear_decisions_rejects_a_symlink_folder_without_touching_the_real_log(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    log = real / "decisions.jsonl"
    log.write_text('{"route": "local"}\n', encoding="utf-8")
    link = tmp_path / "link"
    symlink_or_skip(link, real)

    entries = clear_decisions(str(link))

    assert entries == 0
    assert log.read_text(encoding="utf-8") == '{"route": "local"}\n'


def test_clear_decisions_rejects_a_file_as_folder(tmp_path):
    folder = tmp_path / "not-a-folder"
    folder.write_text("keep\n", encoding="utf-8")

    entries = clear_decisions(str(folder))

    assert entries == 0
    assert folder.read_text(encoding="utf-8") == "keep\n"


def test_clear_decisions_skips_a_hardlinked_log_without_removing_the_target(tmp_path):
    target = tmp_path / "victim.txt"
    target.write_text("keep\n", encoding="utf-8")
    link = Path(decisions_path(str(tmp_path)))
    try:
        os.link(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("hardlinks are unavailable")

    entries = clear_decisions(str(tmp_path))

    assert entries == 0
    assert link.exists()
    assert target.read_text(encoding="utf-8") == "keep\n"
    assert target.stat().st_nlink == 2


def test_clear_decisions_skips_a_foreign_owned_log(tmp_path, monkeypatch):
    if not hasattr(os, "getuid"):
        pytest.skip("file ownership is unavailable")
    log = Path(decisions_path(str(tmp_path)))
    log.write_text("keep\n", encoding="utf-8")
    monkeypatch.setattr(os, "getuid", lambda: log.stat().st_uid + 1)

    entries = clear_decisions(str(tmp_path))

    assert entries == 0
    assert log.read_text(encoding="utf-8") == "keep\n"


def test_clear_decisions_counts_and_removes_an_owned_log_with_invalid_utf8(tmp_path):
    log = Path(decisions_path(str(tmp_path)))
    log.write_bytes(b'{"route": "local"}\n\xff\xfe\n\n')

    entries = clear_decisions(str(tmp_path))

    assert entries == 2
    assert not log.exists()


def test_clear_decisions_keeps_unsafe_rotations_and_removes_safe_ones(tmp_path):
    base = Path(decisions_path(str(tmp_path)))
    base.write_text('{"route": "local"}\n', encoding="utf-8")
    rotation = Path(str(base) + ".1")
    target = tmp_path / "victim.txt"
    target.write_text("keep\n", encoding="utf-8")
    symlink_or_skip(rotation, target)

    entries = clear_decisions(str(tmp_path))

    assert entries == 1
    assert not base.exists()
    assert rotation.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_clear_decisions_leaves_a_subdirectory_named_like_a_rotation(tmp_path):
    nested = Path(decisions_path(str(tmp_path)) + ".1")
    nested.mkdir()
    marker = nested / "keep.txt"
    marker.write_text("keep\n", encoding="utf-8")

    entries = clear_decisions(str(tmp_path))

    assert entries == 0
    assert marker.read_text(encoding="utf-8") == "keep\n"
