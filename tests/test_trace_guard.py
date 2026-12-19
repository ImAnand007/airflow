from __future__ import annotations

import stat
from pathlib import Path

import pytest

from runtime.usage_log import _create_trace_file, write_trace


def test_write_trace_accepts_request_and_answer_with_opaque_ids(tmp_path: Path) -> None:
    request_id = write_trace(str(tmp_path), "request", "hello")
    answer_id = write_trace(str(tmp_path), "answer", "world")

    assert request_id is not None and len(request_id) == 16 and request_id.isalnum()
    assert answer_id is not None and len(answer_id) == 16 and answer_id.isalnum()
    assert (tmp_path / f"{request_id}-request.txt").read_text(encoding="utf-8") == "hello"
    assert (tmp_path / f"{answer_id}-answer.txt").read_text(encoding="utf-8") == "world"


@pytest.mark.parametrize(
    "kind",
    ["", "other", "../escape", "request/../answer", "request\\answer", "request\x00answer"],
)
def test_write_trace_rejects_unsupported_kinds(kind: str, tmp_path: Path) -> None:
    trace_id = write_trace(str(tmp_path), kind, "private")

    assert trace_id is None
    assert list(tmp_path.iterdir()) == []


def test_create_trace_file_rejects_a_path_traversal_name(tmp_path: Path) -> None:
    created = _create_trace_file(str(tmp_path), "../escape-request.txt", "private")

    assert created is False
    assert list(tmp_path.iterdir()) == []


def test_write_trace_creates_new_private_folders_and_file(tmp_path: Path) -> None:
    folder = tmp_path / "private" / "traces"

    trace_id = write_trace(str(folder), "request", "private")

    assert trace_id is not None
    assert stat.S_IMODE((tmp_path / "private").stat().st_mode) == 0o700
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE((folder / f"{trace_id}-request.txt").stat().st_mode) == 0o600


def test_write_trace_keeps_an_existing_folder_mode(tmp_path: Path) -> None:
    folder = tmp_path / "existing"
    folder.mkdir()
    folder.chmod(0o755)

    trace_id = write_trace(str(folder), "request", "private")

    assert trace_id is not None
    assert stat.S_IMODE(folder.stat().st_mode) == 0o755


def test_write_trace_rejects_a_symlink_folder(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are unavailable")

    trace_id = write_trace(str(link), "request", "private")

    assert trace_id is None
    assert list(target.iterdir()) == []
