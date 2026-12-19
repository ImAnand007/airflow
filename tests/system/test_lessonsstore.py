"""The lessons file: bounded retention, deletion, the offline export, and what it never holds."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from runtime import lessons, lessonsstore, lessontemplates


class FakeClock:
    """A clock that never moves by itself; a test sets `.when` to travel."""

    def __init__(self, when=None):
        self.when = when or datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.when


def store_at(tmp_path, clock=None) -> lessonsstore.LessonStore:
    return lessonsstore.LessonStore(str(tmp_path / "lessons.json"), clock=clock)


# --- record ---------------------------------------------------------------------------------

def test_a_failure_is_kept_as_a_lesson(tmp_path):
    store = store_at(tmp_path)
    lesson = store.record(lessons.Failure(code="action_failed", lang="es"))
    assert lesson is not None
    assert [item.id for item in store.items()] == [lesson.id]
    assert lesson.code == "action_failed" and lesson.lang == "es"


def test_a_code_outside_the_allowlist_is_not_kept(tmp_path):
    store = store_at(tmp_path)
    assert store.record(lessons.Failure(code="made_up", lang="es")) is None
    assert store.items() == []


def test_the_same_failure_in_the_same_second_is_not_kept_twice(tmp_path):
    store = store_at(tmp_path, clock=FakeClock())
    store.record(lessons.Failure(code="action_stale", lang="es"))
    store.record(lessons.Failure(code="action_stale", lang="es"))
    assert len(store.items()) == 1


def test_at_most_200_lessons_are_kept_and_the_oldest_go(tmp_path):
    clock = FakeClock()
    store = store_at(tmp_path, clock=clock)
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for second in range(lessonsstore.MAX_LESSONS + 5):
        clock.when = base + timedelta(seconds=second)
        store.record(lessons.Failure(code="action_failed", lang="es"))
    kept = store.items()
    assert len(kept) == lessonsstore.MAX_LESSONS
    assert kept[0].id != "lesson-action_failed-es-20260101T000000"


# --- forget and clear -----------------------------------------------------------------------

def test_forget_drops_one_lesson(tmp_path):
    store = store_at(tmp_path)
    lesson = store.record(lessons.Failure(code="action_failed", lang="es"))
    assert store.forget(lesson.id) is True
    assert store.forget(lesson.id) is False
    assert store.items() == []


def test_clear_drops_every_lesson_and_says_how_many(tmp_path):
    clock = FakeClock()
    store = store_at(tmp_path, clock=clock)
    store.record(lessons.Failure(code="action_failed", lang="es"))
    clock.when = datetime(2026, 1, 2, tzinfo=timezone.utc)
    store.record(lessons.Failure(code="action_stale", lang="en"))
    assert store.clear() == 2
    assert store.items() == []


# --- the file itself ------------------------------------------------------------------------

def test_a_lesson_round_trips_through_the_file(tmp_path):
    path = tmp_path / "lessons.json"
    lessonsstore.LessonStore(str(path)).record(lessons.Failure(code="action_refused", lang="en"))
    again = lessonsstore.LessonStore(str(path))
    assert [item.code for item in again.items()] == ["action_refused"]
    assert again.items()[0].lang == "en"


def test_a_missing_or_broken_file_is_an_empty_store(tmp_path):
    path = tmp_path / "lessons.json"
    assert lessonsstore.LessonStore(str(path)).items() == []
    path.write_text("{ not json", encoding="utf-8")
    assert lessonsstore.LessonStore(str(path)).items() == []
    entry = {"id": "x", "code": "action_failed", "lang": "es", "made": "2026-01-01"}
    path.write_text(json.dumps({"version": 99, "lessons": [entry]}), encoding="utf-8")
    assert lessonsstore.LessonStore(str(path)).items() == []


def test_a_malformed_or_unknown_entry_is_skipped(tmp_path):
    path = tmp_path / "lessons.json"
    path.write_text(json.dumps({"version": 1, "lessons": [
        {"id": "a", "code": "action_failed", "lang": "es", "made": "2026-01-01"},
        "not a lesson",
        {"id": "b", "code": "made_up", "lang": "es", "made": "2026-01-01"},
        {"id": "c", "code": "action_stale", "lang": "xx", "made": "2026-01-01"},
        {"code": "action_stale", "lang": "es", "made": "2026-01-01"},
    ]}), encoding="utf-8")
    assert [item.id for item in lessonsstore.LessonStore(str(path)).items()] == ["a"]


def test_the_file_holds_nothing_but_the_code_the_language_and_the_date(tmp_path):
    path = tmp_path / "lessons.json"
    lessonsstore.LessonStore(str(path)).record(lessons.Failure(code="action_failed", lang="es"))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == lessonsstore.VERSION
    assert set(data["lessons"][0]) == {"id", "code", "lang", "made"}


# --- the templates --------------------------------------------------------------------------

def test_every_allowlisted_code_has_a_template():
    assert set(lessontemplates.load_templates()) == set(lessons.FAILURE_CODES)


def test_a_template_missing_a_code_fails_closed(tmp_path):
    path = tmp_path / "lessons.yaml"
    path.write_text("templates: {}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lessontemplates.load_templates(str(path))


def test_a_template_with_scalar_tags_fails_closed(tmp_path):
    path = tmp_path / "lessons.yaml"
    path.write_text(
        "templates:\n"
        "  action_failed:\n"
        "    say: {es: 'abrí', en: 'open'}\n"
        "    start: []\n"
        "    expect: [{steps_at_most: 1}]\n"
        "    max_seconds: 1\n"
        "    tags: lesson\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lessontemplates.load_templates(str(path))


# --- the export -----------------------------------------------------------------------------

def test_export_writes_a_benchmark_task_file(tmp_path):
    store = store_at(tmp_path)
    store.record(lessons.Failure(code="action_failed", lang="es"))
    out = tmp_path / "tasks.yaml"
    assert store.export(str(out)) == 1

    from benchmark import tasks as benchmark_tasks
    loaded = benchmark_tasks.load(str(out))
    assert len(loaded) == 1
    assert loaded[0].id.startswith("lesson-action_failed-es-")
    assert loaded[0].say["es"] and loaded[0].say["en"]
    assert loaded[0].tags == ("lesson", "action_failed")


def test_export_of_an_empty_store_writes_an_empty_file(tmp_path):
    out = tmp_path / "tasks.yaml"
    assert store_at(tmp_path).export(str(out)) == 0
    assert yaml.safe_load(out.read_text(encoding="utf-8")) == []


# --- the path -------------------------------------------------------------------------------

def test_the_path_is_the_argument_then_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS_FILE", str(tmp_path / "env.json"))
    assert lessonsstore.LessonStore().path == str(tmp_path / "env.json")
    assert lessonsstore.LessonStore(str(tmp_path / "given.json")).path == str(tmp_path / "given.json")
    monkeypatch.delenv("FREEFALL_LESSONS_FILE")
    monkeypatch.delenv("CHE_LESSONS_FILE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert lessonsstore.LessonStore().path == str(tmp_path / "Library/Application Support/Freefall/lessons.json")
