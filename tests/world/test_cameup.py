from __future__ import annotations

import pytest

from runtime.result import DONE, FAILED
from runtime.snapshot import Snapshot
from runtime.world.reasons import ALREADY_ON

from .mac import Mac, control, perform, screen

BYPASS = 'checkbox "Night bypass"'
PRESS = f"press {BYPASS}"
BEFORE = screen('checkbox "Night"')


def _is_pressed(shown: Snapshot, planned_on: Snapshot) -> bool:
    mac = Mac(shown)

    outcome = perform(mac, PRESS, planned_on=planned_on)

    assert outcome.result.status == (DONE if mac.ran else FAILED)
    assert mac.ran or outcome.result.detail == ALREADY_ON
    return mac.ran == [PRESS]


def test_a_checkbox_that_came_up_already_on_is_not_turned_off_by_a_line_written_before_it_was_seen() -> None:
    assert not _is_pressed(screen(control(BYPASS, selected=True)), BEFORE)


@pytest.mark.parametrize(("shown", "planned_on"), [
    (screen(control(BYPASS)), BEFORE),
    (screen(control(BYPASS, selected=True)), screen(control(BYPASS, selected=True))),
])
def test_a_checkbox_that_came_up_off_or_that_the_planner_saw_is_pressed(shown: Snapshot, planned_on: Snapshot) -> None:
    assert _is_pressed(shown, planned_on)
