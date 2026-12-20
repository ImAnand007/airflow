import pytest

from runtime.progress.tracker import STUCK
from tests.planning.test_longtask import BoardSession, Planner


@pytest.mark.parametrize("period", range(4, 11))
def test_a_closed_cycle_stops_after_three_repetitions(period: int) -> None:
    steps = [f"press #{index + 1}" for index in range(period)]
    session = BoardSession(Planner(steps * 4), rounds=50)
    session.advancing = False

    report = session.handle("Try the controls", "en")

    assert report.error == STUCK
    assert session.ex.ran == steps * 3


def test_same_actions_with_new_results_keep_going() -> None:
    steps = ["press #1", "press #2", "press #3", "press #4"] * 6
    session = BoardSession(Planner([*steps, "done"]), rounds=30)

    report = session.handle("Try the controls", "en")

    assert report.finished
    assert session.ex.ran == steps
