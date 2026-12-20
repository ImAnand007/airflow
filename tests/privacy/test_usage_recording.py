from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.metrics import Store
from runtime.usage_log import is_recording_enabled, write_usage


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
