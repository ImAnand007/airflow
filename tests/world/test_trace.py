from __future__ import annotations

from runtime.actions import parse_line
from runtime.result import DONE, Result
from runtime.world.learn import learn
from runtime.world.record import Trace
from runtime.world.schema import World
from tests.world.episodes import episode
from tests.world.mac import screen

TWINS = ('row "Ana Lopez"', 'row "Ana Lopez"')


def test_the_name_of_a_row_that_could_not_be_told_apart_is_not_stored_with_another_control() -> None:
    trace = Trace()
    trace.step(parse_line("press #1"), screen(*TWINS), Result(DONE, ""))
    trace.step(parse_line("press #3"), screen(*TWINS, 'button "Details"'), Result(DONE, ""))
    trace.saw(screen(*TWINS, 'button "Call Ana Lopez"', 'button "Close"'))

    world, _ = learn(World(), episode("see who that is", *trace.steps, private=tuple(trace.private)))

    assert 'button "Close"' in str(world) and "Ana" not in str(world)
