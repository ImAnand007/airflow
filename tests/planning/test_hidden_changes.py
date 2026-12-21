from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

ROW = Element(1, "AXRow", "row", "Row", offscreen=True)


def _snapshot(*rows: Element) -> Snapshot:
    return Snapshot({"pid": 1}, elements=list(rows), texts=["Workspace"])


def _press() -> Progress:
    progress = Progress(Report(lang="en", transcript="Advance"), [], None)
    progress.observe(_snapshot(ROW))
    progress.applied(Action("key", text="down"))
    return progress


@pytest.mark.parametrize("rows", [
    (),
    (replace(ROW, label="Updated"),),
    (replace(ROW, value="Next"),),
    (replace(ROW, selected=True),),
    (ROW, replace(ROW, id=2)),
])
def test_background_changes_do_not_verify_an_action_or_extend_a_task(rows: tuple[Element, ...]) -> None:
    progress = _press()
    assert progress.observe(_snapshot(*rows))
    assert not progress.has_new_effect
    assert progress.request_finish()
    assert not progress.report.finished


def test_a_row_entering_the_viewport_remains_a_visible_effect() -> None:
    progress = _press()
    assert progress.observe(_snapshot(replace(ROW, offscreen=False)))
    assert progress.has_new_effect
    assert not progress.request_finish()
    assert progress.report.finished


def test_an_effect_once_seen_is_not_taken_away_by_a_later_no_op() -> None:
    progress = _press()
    assert progress.observe(_snapshot(replace(ROW, offscreen=False)))
    assert progress.saw_effect

    assert progress.observe(_snapshot(ROW))
    assert not progress.has_new_effect
    assert progress.saw_effect                  # the rescue still knows the round did something

    progress.forget()
    assert not progress.saw_effect
