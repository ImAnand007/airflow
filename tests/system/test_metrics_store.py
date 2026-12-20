import sqlite3
import stat
from contextlib import closing

import pytest

from runtime.metrics import Event, Store


def connect(path):
    return closing(sqlite3.connect(path))


def event_count(path) -> int:
    with connect(path) as connection:
        return connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_store_creates_the_shared_schema(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 1234.5)
    assert store.record(Event(kind="command", provider="rules", actions=2))

    with connect(path) as connection:
        events_columns = [row[1] for row in connection.execute("PRAGMA table_info(events)")]
        preferences_columns = [row[1] for row in connection.execute("PRAGMA table_info(preferences)")]

    assert events_columns == [
        "at",
        "kind",
        "provider",
        "model",
        "duration_ms",
        "first_ms",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
        "cost_usd",
        "images",
        "actions",
        "audio_seconds",
        "outcome",
        "first_line_ms",
    ]
    assert preferences_columns == ["id", "enabled"]


def test_store_keeps_unknown_fields_as_null(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 99.0)
    event = Event(
        kind="model",
        provider="openrouter",
        model="a/model",
        duration_ms=250.5,
        first_ms=40.0,
        input_tokens=10,
        output_tokens=5,
        cost_usd=0.001,
        images=1,
        outcome="quota",
    )
    assert store.record(event)

    with connect(path) as connection:
        row = connection.execute(
            """
            SELECT at, kind, provider, model, duration_ms, first_ms, input_tokens, output_tokens,
                   cached_tokens, reasoning_tokens, cost_usd, images, actions, audio_seconds, outcome
            FROM events
            """
        ).fetchone()

    assert row == (
        99.0,
        "model",
        "openrouter",
        "a/model",
        250.5,
        40.0,
        10,
        5,
        None,
        None,
        0.001,
        1,
        0,
        None,
        "quota",
    )


def test_speech_event_stores_audio_seconds(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 10.0)
    assert store.record(Event(kind="speech", provider="local", audio_seconds=1.25, outcome="error"))

    with connect(path) as connection:
        row = connection.execute(
            "SELECT kind, provider, audio_seconds, duration_ms, outcome FROM events"
        ).fetchone()

    assert row == ("speech", "local", 1.25, None, "error")


def test_store_creates_owner_only_permissions(tmp_path):
    path = tmp_path / "nested" / "usage.sqlite3"
    store = Store(path)
    assert store.record(Event(kind="command", provider="rules"))

    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_store_narrows_existing_file_permissions_without_widening_read_only(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path)
    assert store.record(Event(kind="command", provider="rules"))
    path.chmod(0o644)
    path.parent.chmod(0o755)

    assert store.record(Event(kind="command", provider="rules"))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700

    path.chmod(0o400)
    assert Store(path).record(Event(kind="command", provider="rules")) is False
    assert stat.S_IMODE(path.stat().st_mode) == 0o400


def test_missing_database_defaults_to_enabled_without_creating_files(tmp_path):
    path = tmp_path / "missing" / "usage.sqlite3"
    store = Store(path)

    assert store.enabled() is True
    assert store.month_cost() == 0.0
    assert not path.exists()
    assert not path.parent.exists()


def test_absent_preference_row_defaults_to_enabled(tmp_path):
    path = tmp_path / "usage.sqlite3"
    store = Store(path)
    assert store.record(Event(kind="command", provider="rules"))

    with connect(path) as connection:
        row = connection.execute("SELECT * FROM preferences WHERE id = 1").fetchone()

    assert row is None
    assert store.enabled() is True


def test_disabling_works_across_connections_and_deleting_events(tmp_path):
    path = tmp_path / "usage.sqlite3"
    first = Store(path, clock=lambda: 500.0)
    second = Store(path, clock=lambda: 600.0)
    assert first.record(Event(kind="command", provider="rules", actions=1))
    assert first.set_enabled(False)

    assert second.enabled() is False
    assert second.record(Event(kind="command", provider="rules", actions=1)) is False
    assert event_count(path) == 1

    with connect(path) as connection:
        connection.execute("DELETE FROM events")
        connection.commit()
        preference = connection.execute("SELECT id, enabled FROM preferences WHERE id = 1").fetchone()

    assert preference == (1, 0)
    assert second.enabled() is False
    assert first.record(Event(kind="command", provider="rules", actions=1)) is False
    assert event_count(path) == 0

    assert second.set_enabled(True)
    assert first.enabled() is True
    assert first.record(Event(kind="command", provider="rules", actions=1))
    assert event_count(path) == 1


def test_set_enabled_requires_a_boolean(tmp_path):
    store = Store(tmp_path / "usage.sqlite3")

    with pytest.raises(ValueError):
        store.set_enabled(1)


def test_usage_is_not_recorded_in_the_database_when_the_person_turns_metrics_off(tmp_path):
    from runtime import preferences

    path = tmp_path / "usage.sqlite3"
    store = Store(path, clock=lambda: 1.0)
    preferences.save(preferences.Preferences(metrics=False), str(tmp_path / "settings.json"))
    try:
        assert store.enabled() is False
        assert store.record(Event(kind="command", provider="rules")) is False
        assert not path.exists()
    finally:
        preferences.reset()


def test_usage_is_not_written_to_the_log_when_the_person_turns_metrics_off(tmp_path):
    from runtime import preferences
    from runtime.usage_log import write_usage

    path = tmp_path / "usage.jsonl"
    preferences.save(preferences.Preferences(metrics=False), str(tmp_path / "settings.json"))
    try:
        write_usage(str(path), {"t": 1.0, "provider": "fake"})
        assert not path.exists()
    finally:
        preferences.reset()
