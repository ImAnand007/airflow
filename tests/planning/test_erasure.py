from __future__ import annotations

import pytest

from runtime import erasure
from runtime.request import user_message
from runtime.revision import STALE_READ
from runtime.taskends import LEFT_OVER

HELD_BACK = f"key delete   -> stale: {STALE_READ}"


@pytest.mark.parametrize("history", [
    [HELD_BACK], ["key delete", HELD_BACK, "look   -> a picture is attached to this turn", "Visible text changed."],
    ["key cmd+backspace   -> stale: the selection could not be verified before dispatch"]])
def test_a_planner_is_told_that_an_erase_that_was_held_back_erased_nothing(history: list[str]) -> None:
    told = user_message("en", "delete the first line", None, history)

    assert "did not run: it erased nothing" in told and "only then send it once" in told


@pytest.mark.parametrize("history", [
    [], ["key delete"], [HELD_BACK, "key shift+end"], ["key enter   -> stale: the selection changed before the key"],
    ["key delete   -> failed: a dialog is open"], [f"key delete   -> {LEFT_OVER}"], ['type "key delete"   -> stale: changed']])
def test_nothing_is_said_of_an_erase_that_ran_or_that_is_no_longer_the_last_step(history: list[str]) -> None:
    assert erasure.hint(history) == ""


def test_the_steps_that_ran_leave_out_what_was_held_back_and_what_only_looked() -> None:
    history = ["key cmd+f", HELD_BACK, f"key enter   -> {LEFT_OVER}", "look", "key delete   -> brought up: a list"]

    assert erasure.steps_that_ran(history) == ["key cmd+f", "key delete"]
