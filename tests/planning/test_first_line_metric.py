from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import fields
from pathlib import Path

import pytest

from runtime.intelligence.request import event_for
from runtime.metrics import Event, Store
from runtime.planner import Call

LEGACY_EVENTS_TABLE = """
CREATE TABLE events (
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    duration_ms REAL,
    first_ms REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cached_tokens INTEGER,
    reasoning_tokens INTEGER,
    cost_usd REAL,
    images INTEGER NOT NULL,
    actions INTEGER NOT NULL,
    audio_seconds REAL,
    outcome TEXT NOT NULL
)
"""

LEGACY_ROW = (
    100.0, "model", "openrouter", "legacy/model", 300.0, 40.0,
    10, 5, None, None, 0.02, 0, 1, None, "ok",
)


def connect(path: Path) -> sqlite3.Connection:
    return closing(sqlite3.connect(path))


def event_columns(path: Path) -> list[str]:
    with connect(path) as connection:
        return [row[1] for row in connection.execute("PRAGMA table_info(events)")]


def event_rows(path: Path) -> list[tuple[object, ...]]:
    with connect(path) as connection:
        return connection.execute("SELECT * FROM events ORDER BY at").fetchall()


def create_legacy(path: Path, enabled: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(LEGACY_EVENTS_TABLE)
        if enabled is not None:
            connection.execute("CREATE TABLE preferences (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
            connection.execute("INSERT INTO preferences (id, enabled) VALUES (1, ?)", (enabled,))
        connection.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            LEGACY_ROW,
        )
        connection.commit()


def test_first_line_ms_is_the_last_event_field_and_defaults_to_none() -> None:
    event = Event(kind="command", provider="rules")

    assert [field.name for field in fields(Event)][-1] == "first_line_ms"
    assert event.first_line_ms is None


@pytest.mark.parametrize("timing", [0, 15.5])
def test_event_accepts_non_negative_finite_first_line_timings(timing: float) -> None:
    event = Event(kind="model", provider="local", first_line_ms=timing)

    assert event.first_line_ms == timing


@pytest.mark.parametrize("timing", [-1, float("nan"), float("inf"), float("-inf"), True, "15"])
def test_event_rejects_invalid_first_line_timings(timing: object) -> None:
    with pytest.raises(ValueError):
        Event(kind="model", provider="local", first_line_ms=timing)


def test_event_for_distinguishes_first_line_from_first_token() -> None:
    call = Call(
        provider="openrouter", model="vendor/model", ms_first_token=35.0,
        ms_first_line=240.0, ms_total=600.0, prompt_tokens=10, completion_tokens=4,
        usage_reported=True,
    )

    event = event_for(call, "ok", False)

    assert event.first_ms == 35.0
    assert event.first_line_ms == 240.0
    assert event.duration_ms == 600.0


def test_event_for_keeps_missing_first_line_null() -> None:
    call = Call(provider="openrouter", model="vendor/model", ms_first_token=35.0, ms_total=600.0)

    event = event_for(call, "ok", False)

    assert event.first_ms == 35.0
    assert event.first_line_ms is None


def test_store_writes_first_line_and_first_token_separately(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    event = Event("model", "openrouter", "vendor/model", first_ms=40.0, first_line_ms=150.0)

    assert Store(path, clock=lambda: 100.0).record(event)

    with connect(path) as connection:
        row = connection.execute("SELECT first_ms, first_line_ms FROM events").fetchone()

    assert row == (40.0, 150.0)


def test_store_keeps_absent_timings_null(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 100.0)

    assert store.record(Event("model", "openrouter", "first-only/model", first_ms=40.0))
    assert store.record(Event("model", "openrouter", "neither/model"))

    with connect(path) as connection:
        rows = connection.execute(
            "SELECT first_ms, first_line_ms FROM events ORDER BY model"
        ).fetchall()

    assert rows == [(40.0, None), (None, None)]


def test_store_migrates_legacy_events_and_preserves_rows(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    create_legacy(path)

    assert Store(path, clock=lambda: 200.0).record(
        Event("model", "openrouter", "new/model", first_ms=10.0, first_line_ms=90.0)
    )

    assert event_columns(path)[-1] == "first_line_ms"
    rows = event_rows(path)
    assert len(rows) == 2
    assert rows[0] == (*LEGACY_ROW, None)
    assert rows[1][-1] == 90.0


def test_reopening_migrated_store_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    create_legacy(path)

    assert Store(path, clock=lambda: 200.0).record(Event("model", "openrouter", "one", first_line_ms=10.0))
    assert Store(path, clock=lambda: 300.0).record(Event("model", "openrouter", "two", first_line_ms=20.0))

    assert event_columns(path).count("first_line_ms") == 1
    assert len(event_rows(path)) == 3


def test_concurrent_stores_migrate_legacy_table_once(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    create_legacy(path)
    workers = 6
    barrier = threading.Barrier(workers)

    def record(index: int) -> bool:
        barrier.wait()
        event = Event("model", "openrouter", f"model-{index}", first_line_ms=float(index))
        return Store(path, clock=lambda: float(200 + index)).record(event)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(record, range(workers)))

    assert results == [True] * workers
    assert event_columns(path).count("first_line_ms") == 1
    assert len(event_rows(path)) == workers + 1


def test_paused_store_does_not_record_or_migrate_legacy_table(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    create_legacy(path, enabled=0)
    event = Event("model", "openrouter", "paused/model", first_line_ms=90.0)

    assert Store(path).record(event) is False

    assert "first_line_ms" not in event_columns(path)
    assert event_rows(path) == [LEGACY_ROW]


def test_disabled_store_does_not_record_first_line_events(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 100.0)
    assert store.record(Event("command", "rules"))
    assert store.set_enabled(False)

    assert store.record(Event("model", "openrouter", "paused/model", first_line_ms=90.0)) is False

    assert len(event_rows(path)) == 1


def test_read_paths_do_not_migrate_legacy_database(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    create_legacy(path)
    store = Store(path)
    before = path.read_bytes()

    assert store.enabled() is True
    assert store.month_cost() == 0.0

    assert "first_line_ms" not in event_columns(path)
    assert event_rows(path) == [LEGACY_ROW]
    assert path.read_bytes() == before
