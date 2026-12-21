from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

FIELD = Element(1, "AXTextField", "textfield", "Name", value="Original", handle="a")
OTHER = replace(FIELD, id=2, handle="b")
EDIT = Action("type", target=1, text="Revised")


def _snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app={"pid": 7}, elements=list(elements))


def _progress() -> Progress:
    progress = Progress(Report(lang="en", transcript="Update the fields"), [], None)
    progress.observe(_snapshot(FIELD, OTHER))

    return progress


def test_unrelated_success_does_not_clear_an_unobserved_edit() -> None:
    progress = _progress()
    progress.applied(EDIT, _snapshot(FIELD, OTHER))
    progress.observe(_snapshot(FIELD, replace(OTHER, value="Revised")))
    progress.applied(Action("press", target=2))
    progress.observe(_snapshot(FIELD, replace(OTHER, selected=True)))

    progress.request_finish()

    assert not progress.report.finished


@pytest.mark.parametrize("changed", [
    replace(FIELD, value="Revised", handle="replacement"),
    replace(FIELD, value="Revised", secure=True),
    replace(FIELD, value="Revised", offscreen=True),
    replace(FIELD, value="Not revised"),
    replace(FIELD, value="Revised", kind="button"),
])
def test_the_same_identity_and_expected_readback_are_required(changed: Element) -> None:
    progress = _progress()
    progress.applied(EDIT, _snapshot(FIELD, OTHER))
    progress.observe(_snapshot(changed, OTHER))

    progress.request_finish()

    assert not progress.report.finished


def test_a_delayed_edit_can_be_verified_after_renumbering() -> None:
    progress = _progress()
    progress.applied(EDIT, _snapshot(FIELD, OTHER))
    progress.observe(_snapshot(FIELD, OTHER))
    progress.observe(_snapshot(replace(FIELD, id=3, value="Revised"), OTHER))

    progress.request_finish()

    assert progress.report.finished


def test_a_failed_edit_can_be_repaired() -> None:
    progress = _progress()
    progress.applied(EDIT, _snapshot(FIELD, OTHER))
    progress.observe(_snapshot(FIELD, OTHER))
    progress.applied(EDIT, _snapshot(FIELD, OTHER))
    progress.observe(_snapshot(replace(FIELD, value="Revised"), OTHER))

    progress.request_finish()

    assert progress.report.finished

def test_pending_edits_are_public_until_read_back() -> None:
    progress = _progress()
    progress.applied(EDIT, _snapshot(FIELD, OTHER))

    assert progress.has_pending_edits

    progress.observe(_snapshot(replace(FIELD, value="Revised"), OTHER))

    assert not progress.has_pending_edits
