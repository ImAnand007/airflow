from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.result import DONE, Result
from runtime.world.learn import learn
from runtime.world.record import Trace
from runtime.world.schema import Outcome, World
from tests.world.episodes import episode, step
from tests.world.mac import screen

TWINS = ('row "Ana Lopez"', 'row "Ana Lopez"')


def test_the_name_of_a_row_that_could_not_be_told_apart_is_not_stored_with_another_control() -> None:
    trace = Trace()
    trace.step(parse_line("press #1"), screen(*TWINS), Result(DONE, ""))
    trace.step(parse_line("press #3"), screen(*TWINS, 'button "Details"'), Result(DONE, ""))
    trace.saw(screen(*TWINS, 'button "Call Ana Lopez"', 'button "Close"'))

    world, _ = learn(World(), episode("see who that is", *trace.steps, private=tuple(trace.private)))

    assert 'button "Close"' in str(world) and "Ana" not in str(world)


SEEN = {"is_verified": True}
CHANGED = {"is_shown": True}
NOTHING: dict[str, bool] = {}


@pytest.mark.parametrize(("outcomes", "is_verified"), [
    ((SEEN, SEEN), True), ((CHANGED, SEEN), True), ((SEEN, CHANGED), False), ((NOTHING, SEEN), False),
])
def test_a_line_before_the_last_only_has_to_have_changed_its_own_app(outcomes: tuple, is_verified: bool) -> None:
    trace, steps = Trace(), (step('press button "Go"'),)
    for outcome in outcomes:
        trace.performed(parse_line('run "go"'), Outcome(Result(DONE, ""), steps, **outcome))

    assert trace.is_verified is is_verified


def test_a_step_of_a_planner_has_to_be_checked_by_it() -> None:
    trace = Trace()
    trace.step(parse_line("press #1"), screen('button "Go"'), Result(DONE, ""))
    trace.performed(parse_line('run "go"'), Outcome(Result(DONE, ""), (step('press button "Go"'),), **SEEN))

    assert not trace.is_verified
