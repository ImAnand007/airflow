"""Failure codes, the opt-in, and the lesson a failure becomes. Nothing here touches the Mac."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from runtime import lessons


def report(**fields):
    base = dict(lang="es", error="", refused=False, actions=[], answer="", private=False)
    base.update(fields)

    return SimpleNamespace(**base)


# --- classify: the allowlisted codes --------------------------------------------------------

def test_a_planner_error_is_a_command_error():
    assert lessons.classify(report(error="BrainError: no planner")) == "command_error"


def test_a_refusal_by_the_user_is_an_action_refusal():
    assert lessons.classify(report(refused=True)) == "action_refused"


def test_a_stale_element_is_an_action_stale():
    assert lessons.classify(report(actions=[{"line": "press #1", "status": "stale"}])) == "action_stale"


def test_a_failed_action_is_an_action_failed():
    assert lessons.classify(report(actions=[{"line": "press #1", "status": "failed"}])) == "action_failed"


def test_a_command_that_did_nothing_is_nothing_done():
    assert lessons.classify(report()) == "nothing_done"


def test_a_command_that_answered_or_acted_did_not_fail():
    assert lessons.classify(report(answer="listo")) is None
    assert lessons.classify(report(actions=[{"line": "press #1", "status": "done"}])) is None


def test_a_refusal_wins_over_the_error_it_also_sets():
    mixed = report(error="the user said no", refused=True, actions=[{"line": "press #1", "status": "failed"}])
    assert lessons.classify(mixed) == "action_refused"


def test_an_error_wins_over_every_other_symptom():
    mixed = report(error="boom", actions=[{"line": "press #1", "status": "failed"}])
    assert lessons.classify(mixed) == "command_error"


# --- failure_of: only the code and the language ---------------------------------------------

def test_failure_of_keeps_the_code_and_the_language():
    failure = lessons.failure_of(report(lang="en", actions=[{"line": "x", "status": "failed"}]))
    assert failure == lessons.Failure(code="action_failed", lang="en")


def test_failure_of_a_success_is_none():
    assert lessons.failure_of(report(answer="ok")) is None


def test_a_failure_keeps_none_of_what_the_command_said_or_saw():
    said = report(actions=[{"line": 'type #7 "mi contrasena"', "status": "failed",
                            "detail": "com.example.app /Users/ana/secret.txt"}])
    failure = lessons.failure_of(said)
    assert failure == lessons.Failure(code="action_failed", lang="es")
    assert "contrasena" not in repr(failure) and "secret" not in repr(failure)


# --- lesson_from_failure --------------------------------------------------------------------

def test_a_lesson_holds_only_the_code_the_language_and_the_date():
    now = datetime(2026, 3, 4, 5, 6, 7, tzinfo=timezone.utc)
    lesson = lessons.lesson_from_failure(lessons.Failure(code="action_stale", lang="es"), now)
    assert lesson.id == "lesson-action_stale-es-20260304T050607"
    assert lesson.code == "action_stale" and lesson.lang == "es" and lesson.made == "2026-03-04"


def test_a_code_outside_the_allowlist_becomes_no_lesson():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert lessons.lesson_from_failure(lessons.Failure(code="made_up", lang="es"), now) is None


# --- the opt-in -----------------------------------------------------------------------------

def test_lessons_are_off_by_default(tmp_path):
    assert lessons.enabled(environ={}, path=str(tmp_path / "settings.json")) is False


def test_the_environment_turns_lessons_on_and_off(tmp_path):
    path = str(tmp_path / "settings.json")
    assert lessons.enabled(environ={"FREEFALL_LESSONS": "1"}, path=path) is True
    assert lessons.enabled(environ={"FREEFALL_LESSONS": "yes"}, path=path) is True
    assert lessons.enabled(environ={"FREEFALL_LESSONS": "0"}, path=path) is False
    assert lessons.enabled(environ={"CHE_LESSONS": "on"}, path=path) is True


def test_the_setting_is_the_choice_when_the_environment_is_silent(tmp_path):
    path = str(tmp_path / "settings.json")
    lessons.choose(True, path)
    assert lessons.enabled(environ={}, path=path) is True
    lessons.choose(False, path)
    assert lessons.enabled(environ={}, path=path) is False


def test_the_environment_wins_over_the_setting(tmp_path):
    path = str(tmp_path / "settings.json")
    lessons.choose(True, path)
    assert lessons.enabled(environ={"FREEFALL_LESSONS": "off"}, path=path) is False


def test_choosing_leaves_the_other_settings_as_they_are(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"cloud": true}', encoding="utf-8")

    lessons.choose(True, str(path))

    assert json.loads(path.read_text(encoding="utf-8")) == {"cloud": True, "lessons": True}


def test_saving_preferences_keeps_the_lessons_choice(tmp_path):
    from runtime import preferences
    path = str(tmp_path / "settings.json")
    lessons.choose(True, path)

    preferences.save(preferences.Preferences(background=False), path)

    assert lessons.enabled(environ={}, path=path) is True
