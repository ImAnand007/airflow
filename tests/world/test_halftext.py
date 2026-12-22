from __future__ import annotations

from runtime.actions import Action
from runtime.effects import Effect
from runtime.result import DONE, FAILED, Result
from runtime.session_types import Report
from runtime.world.course import Course
from runtime.world.schema import World

from .desk import Desk, Planner


def test_a_text_that_was_left_in_half_is_a_gap_and_not_a_step_that_never_was() -> None:
    desk = Desk()
    desk.app, desk.is_open = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 7}, True
    course = Course(Report(lang="en", transcript="write a note"), [], None, Planner([]), lambda: 0.0,
                    lambda work: None, World())

    course.record(Action("type", target=2, text="half "), desk.screen(), Result(FAILED, "", effect=Effect.PARTIAL))
    course.record(Action("type", target=2, text="the rest"), desk.screen(), Result(DONE, ""))
    course.record(Action("press", target=3), desk.screen(), Result(FAILED, ""))

    half, rest = course.trace.steps
    assert half is None and rest.action.text == "the rest"
