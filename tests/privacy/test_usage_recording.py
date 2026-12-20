from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.metrics import Store
from runtime.usage_log import clear, is_recording_enabled, write_usage


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the user's home at a temporary folder so the real Mac is never read."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))


def recording_database(home: Path) -> Path:
    return home / "Library" / "Application Support" / "Freefall" / "usage.sqlite3"


def test_usage_log_writes_nothing_while_recording_is_off(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    assert Store(recording_database(tmp_path)).set_enabled(False)

    write_usage(str(path), {"t": 1.0, "provider": "fake"})

    assert not path.exists()


def test_usage_log_writes_while_recording_is_on(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"

    write_usage(str(path), {"t": 1.0, "provider": "fake"})

    assert json.loads(path.read_text(encoding="utf-8")) == {"t": 1.0, "provider": "fake"}


def test_usage_recording_reads_the_flag_the_metrics_store_writes(tmp_path: Path) -> None:
    store = Store(recording_database(tmp_path))
    assert store.set_enabled(False)

    assert is_recording_enabled() is False

    assert store.set_enabled(True)
    assert is_recording_enabled() is True


def test_usage_recording_defaults_to_on_without_a_database() -> None:
    assert is_recording_enabled() is True


def test_clear_removes_the_usage_log_and_its_rotations(tmp_path: Path) -> None:
    for name in ("usage.jsonl", "usage.jsonl.1", "usage.jsonl.2"):
        (tmp_path / name).write_text('{"t": 1.0}\n', encoding="utf-8")

    removed = clear(str(tmp_path))

    assert removed == 3
    assert list(tmp_path.iterdir()) == []


def test_clear_leaves_other_logs_and_suffixes_alone(tmp_path: Path) -> None:
    (tmp_path / "usage.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / "session.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / "usage.jsonl.notes").write_text("keep\n", encoding="utf-8")

    removed = clear(str(tmp_path))

    assert removed == 1
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ["session.jsonl", "usage.jsonl.notes"]


def test_clear_never_follows_a_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_text("safe\n", encoding="utf-8")
    link = tmp_path / "usage.jsonl"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")

    removed = clear(str(tmp_path))

    assert removed == 0
    assert target.read_text(encoding="utf-8") == "safe\n"
    assert link.is_symlink()


def test_clear_removes_the_log_even_while_recording_is_off(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    path.write_text("{}\n", encoding="utf-8")
    assert Store(recording_database(tmp_path)).set_enabled(False)

    assert clear(str(tmp_path)) == 1
    assert not path.exists()


def test_clear_of_a_missing_folder_removes_nothing(tmp_path: Path) -> None:
    assert clear(str(tmp_path / "missing")) == 0
