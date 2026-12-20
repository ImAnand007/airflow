from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

PRESS = Action("press", target=1)
CONTROL = Element(1, "AXSwitch", "switch", "Atlas", handle="first")
OTHER = replace(CONTROL, id=2, handle="second")


def _snapshot(control: Element, tick: int = 0) -> Snapshot:
    other = replace(OTHER, selected=bool(tick))
    return Snapshot({"pid": 7}, elements=[control, other], texts=[f"Page {tick}"])


def _press(control: Element) -> Progress:
    progress = Progress(Report("en", "Atlas"), [], None)
    snapshot = _snapshot(control)
    assert progress.observe(snapshot)
    progress.applied(PRESS, snapshot)
    return progress


@pytest.mark.parametrize(("role", "kind", "selected"), [
    ("AXSwitch", "switch", True), ("AXSwitch", "switch", False),
    ("AXCheckBox", "checkbox", True), ("AXCheckBox", "checkbox", False),
    ("AXTab", "tab", False), ("AXRadioButton", "radio", False),
])
def test_only_the_pressed_control_can_prove_a_state_change(role: str, kind: str, selected: bool) -> None:
    control = replace(CONTROL, role=role, kind=kind, selected=selected)
    progress = _press(control)

    assert progress.observe(_snapshot(control, 1))
    assert not progress.has_new_effect
    assert progress.request_finish()
    assert not progress.report.finished

    assert progress.observe(_snapshot(replace(control, id=4, selected=not selected), 2))
    assert not progress.request_finish()
    assert progress.report.finished


@pytest.mark.parametrize("other", [
    replace(CONTROL, handle="replacement"), replace(CONTROL, offscreen=True),
    replace(CONTROL, secure=True), replace(CONTROL, seen=True), replace(CONTROL, kind="tab"),
])
def test_a_hidden_or_replaced_switch_is_not_evidence(other: Element) -> None:
    progress = _press(CONTROL)
    assert progress.observe(_snapshot(replace(other, selected=True), 1))
    progress.request_finish()
    assert not progress.report.finished


def test_moving_text_cannot_extend_repeated_ineffective_switch_presses() -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    for step in range(3):
        snapshot = _snapshot(CONTROL, step)
        assert progress.observe(snapshot)
        progress.applied(PRESS, snapshot)

    assert not progress.observe(_snapshot(CONTROL, 3))
    assert progress.report.error == STUCK


def test_an_already_selected_tab_can_refresh_content_without_becoming_unselected() -> None:
    tab = replace(CONTROL, role="AXTab", kind="tab", selected=True)
    progress = _press(tab)
    assert progress.observe(_snapshot(tab, 1))
    progress.request_finish()
    assert progress.report.finished


def test_a_pending_switch_survives_an_unrelated_success() -> None:
    progress = _press(CONTROL)
    after = _snapshot(CONTROL, 1)
    assert progress.observe(after)
    progress.applied(Action("press", target=2), after)
    assert progress.observe(_snapshot(CONTROL, 2))
    progress.request_finish()
    assert not progress.report.finished
