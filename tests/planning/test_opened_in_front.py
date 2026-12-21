from __future__ import annotations

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.progress.tracker import ALREADY_IN_FRONT, Progress
from runtime.session import Report


def open_screen(texts: list[str]) -> Snapshot:
    return Snapshot(app={"pid": 1, "bundle_id": "test.editor", "path": "/Applications/Editor.app"},
                    texts=list(texts), elements=[Element(1, "AXButton", "button", "Ok", handle="h")])


def test_an_open_that_lands_where_the_user_already_is_is_not_a_step_without_effect() -> None:
    report = Report(lang="en", transcript="open it")
    history: list[str] = []
    progress = Progress(report, history, None)
    screen = open_screen(["Start"])

    assert progress.observe(screen)
    progress.applied(parse_line('open_app "Editor"'), screen)
    assert progress.observe(screen)

    assert report.no_effect_steps == 0 and progress.ineffective_run == 0
    assert ALREADY_IN_FRONT in history


def test_a_press_that_changes_nothing_is_still_a_step_without_effect() -> None:
    report = Report(lang="en", transcript="press it")
    history: list[str] = []
    progress = Progress(report, history, None)
    screen = open_screen(["Start"])

    assert progress.observe(screen)
    progress.applied(parse_line("press #1"), screen)
    assert progress.observe(screen)

    assert report.no_effect_steps == 1 and progress.ineffective_run == 1
    assert ALREADY_IN_FRONT not in history
