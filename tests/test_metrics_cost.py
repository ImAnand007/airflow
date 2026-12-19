import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime

import pytest

from runtime.metrics import Event, Store


def connect(path):
    return closing(sqlite3.connect(path))


def event_count(path) -> int:
    with connect(path) as connection:
        return connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_month_cost_sums_only_known_costs_in_the_local_calendar_month(tmp_path):
    path = tmp_path / "usage.sqlite3"
    now = datetime(2026, 3, 15, 12, 0).timestamp()
    month_start = datetime(2026, 3, 1, 0, 0).timestamp()
    next_month_start = datetime(2026, 4, 1, 0, 0).timestamp()

    def record_at(timestamp: float, cost: float | None) -> None:
        store = Store(path, clock=lambda: timestamp)
        assert store.record(Event(kind="model", provider="local", cost_usd=cost))

    record_at(month_start - 1.0, 100.0)
    record_at(month_start, 1.25)
    record_at(now, None)
    record_at(now + 1.0, 0.5)
    record_at(next_month_start - 0.001, 2.5)
    record_at(next_month_start, 4.0)

    store = Store(path, clock=lambda: now)
    assert store.month_cost() == pytest.approx(4.25)

    previous_month = Store(path, clock=lambda: month_start - 1.0)
    assert previous_month.month_cost() == pytest.approx(100.0)

    next_month = Store(path, clock=lambda: next_month_start)
    assert next_month.month_cost() == pytest.approx(4.0)


def test_month_cost_is_zero_when_no_cost_is_known(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: datetime(2026, 3, 15, 12, 0).timestamp())
    assert store.record(Event(kind="speech", provider="local", audio_seconds=1.0))

    assert store.month_cost() == 0.0


def test_corrupt_database_fails_closed(tmp_path):
    path = tmp_path / "usage.sqlite3"
    path.write_bytes(b"not a sqlite database")

    store = Store(path)

    assert store.enabled() is False
    assert store.record(Event(kind="command", provider="rules")) is False
    assert store.month_cost() is None
    assert store.set_enabled(True) is False


def test_directory_at_database_path_fails_closed(tmp_path):
    path = tmp_path / "usage.sqlite3"
    path.mkdir()

    store = Store(path)

    assert store.enabled() is False
    assert store.record(Event(kind="command", provider="rules")) is False
    assert store.month_cost() is None
    assert store.set_enabled(False) is False


def test_threads_record_events_through_one_store(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 1000.0)
    assert store.record(Event(kind="command", provider="rules"))

    def record_many(index: int) -> list[bool]:
        return [
            store.record(Event(kind="command", provider="rules", actions=index))
            for _ in range(10)
        ]

    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(record_many, range(8)))

    assert all(all(worker_outcomes) for worker_outcomes in outcomes)
    assert event_count(path) == 81


def test_threads_record_events_through_separate_stores(tmp_path):
    path = tmp_path / "usage.sqlite3"
    Store(path).set_enabled(True)

    def record_many(index: int) -> list[bool]:
        store = Store(path, clock=lambda: 1000.0 + index)
        return [
            store.record(Event(kind="command", provider="rules", actions=index))
            for _ in range(10)
        ]

    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(executor.map(record_many, range(8)))

    assert all(all(worker_outcomes) for worker_outcomes in outcomes)
    assert event_count(path) == 80
