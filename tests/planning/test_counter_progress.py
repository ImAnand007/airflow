import pytest

from runtime.longtask import AutomaticTurns, MAX_REPEATS
from runtime.progress.goals import Outcome, parse_goal
from runtime.progress.tracker import STUCK, UNOBSERVABLE
from runtime.snapshot import Element, Snapshot

from .test_longtask import BoardSession, Planner

INSTRUCTION = "Press next until the counter reaches 20"


class CounterSession(BoardSession):
    conflict = False

    def _read_front(self, heard: object) -> Snapshot:
        screen = super()._read_front(heard)
        screen.texts.append(f"Other {len(self.ex.ran)}")
        if self.conflict:
            screen.texts.append("Counter: 20")

        return screen


def test_unrelated_visible_motion_cannot_credit_a_frozen_counter() -> None:
    session = CounterSession(Planner(["press #1"] * 20 + ["done"]))
    session.advancing = False
    report = session.handle(INSTRUCTION, "en", max_rounds=AutomaticTurns(3))
    assert not report.finished and report.error == STUCK
    assert len(session.ex.ran) == MAX_REPEATS
    assert report.no_effect_steps == MAX_REPEATS


def test_a_moving_counter_keeps_its_allowance_despite_other_changes() -> None:
    session = CounterSession(Planner(["press #1"] * 25))
    report = session.handle(INSTRUCTION, "en", max_rounds=AutomaticTurns(3))
    assert report.finished and not report.error
    assert len(session.ex.ran) == 20


def test_conflicting_counter_readings_are_not_a_verified_result() -> None:
    session = CounterSession(Planner(["press #1"]))
    session.conflict = True
    report = session.handle(INSTRUCTION, "en")
    assert report.error == UNOBSERVABLE and not report.finished
    assert not session.ex.ran


@pytest.mark.parametrize(("command", "labels"), [
    (INSTRUCTION, ["Counter: 20", "Counter: 20"]),
    ("Play until there is a 20 tile", ["10", "20", "30"]),
])
def test_identical_readings_and_independent_tiles_remain_verifiable(command: str, labels: list[str]) -> None:
    goal = parse_goal(command, "en")
    assert goal and goal.inspect(Snapshot({}, texts=labels)) == Outcome.REACHED


class PixelLabelSession(BoardSession):
    def _read_front(self, heard: object) -> Snapshot:
        screen = super()._read_front(heard)
        screen.elements.append(Element(30, "AXStaticText", "statictext", screen.texts.pop(), seen=True))
        return screen


def test_counter_read_from_pixels_alone_can_verify_an_effect() -> None:
    session = PixelLabelSession(Planner(["press #1"] * 25))
    report = session.handle(INSTRUCTION, "en", max_rounds=AutomaticTurns(3))
    assert report.finished and not report.error
    assert len(session.ex.ran) == 20
