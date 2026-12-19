"""The declaration of a background task, and the shipped background task file."""
from __future__ import annotations

import os

import pytest

from benchmark import tasks as T
from benchmark.background.spec import BackgroundSpec, is_declared_target, parse_background
from runtime import lang as L


def test_an_ordinary_task_has_no_background_declaration():
    assert parse_background(None, "t") is None


def test_a_declaration_is_read_with_its_defaults():
    assert parse_background({"target": "com.apple.finder"}, "t") == BackgroundSpec("com.apple.finder", False, None)
    assert parse_background({"target": "browser", "needs_front": True, "close_target_after_seconds": 2},
                            "t") == BackgroundSpec("browser", True, 2.0)


@pytest.mark.parametrize("raw, message", [
    ("finder", "must be a mapping"), ({"needs_front": True}, "target must be a bundle id"),
    ({"target": "Finder"}, "target must be a bundle id"), ({"target": "a.b", "needs_front": "yes"}, "true or false"),
    ({"target": "a.b", "close_target_after_seconds": 0}, "positive number"), ({"target": "a.b", "extra": 1}, "unknown"),
])
def test_a_malformed_declaration_is_refused_naming_its_task(raw, message):
    with pytest.raises(ValueError, match=message):
        parse_background(raw, "bg-task")


def test_the_target_is_a_bundle_id_or_any_known_browser():
    browsers = {"com.google.Chrome", "com.apple.Safari"}

    assert is_declared_target(BackgroundSpec("com.apple.TextEdit"), "com.apple.textedit", browsers)
    assert is_declared_target(BackgroundSpec("browser"), "com.apple.Safari", browsers)
    assert not is_declared_target(BackgroundSpec("browser"), "com.apple.finder", browsers)


def test_the_shipped_background_tasks_cover_every_case_in_both_languages():
    tasks = T.load(os.path.join(L.ROOT, "data", "eval", "background_tasks.yaml"))
    tags = {tag for each in tasks for tag in each.tags}

    assert len(tasks) >= 10 and all(each.background is not None for each in tasks)
    assert all(each.say["es"] and each.say["en"] for each in tasks)
    assert {"document", "controls", "browser", "multistep", "pointer", "closed"} <= tags
    assert any(each.background.needs_front for each in tasks)
    closed = [each for each in tasks if each.background.close_target_after_seconds]
    assert closed and all(("stopped_because", "its window was closed") in each.expect for each in closed)


def test_the_ordinary_task_files_declare_no_background_task():
    for name in ("agent_tasks.yaml", "web_tasks.yaml"):
        assert all(each.background is None for each in T.load(os.path.join(L.ROOT, "data", "eval", name)))


def test_the_stop_reason_check_reads_why_the_command_stopped():
    assert T.CHECKS["stopped_because"]({"stopped_because": "its window was closed"}, "window was closed") == (True, "")
    assert T.CHECKS["stopped_because"]({"stopped_because": ""}, "window was closed")[0] is False


def test_background_and_ordinary_tasks_are_not_run_together(tmp_path):
    mixed = tmp_path / "mixed.yaml"
    mixed.write_text("""
- id: ordinary
  say: {es: hola, en: hi}
  expect: [{url_contains: example}]
  max_seconds: 5
- id: background
  say: {es: hola, en: hi}
  expect: [{url_contains: example}]
  max_seconds: 5
  background: {target: browser}
""", encoding="utf-8")

    with pytest.raises(SystemExit, match="background tasks run on their own"):
        T.main(["--file", str(mixed)])
