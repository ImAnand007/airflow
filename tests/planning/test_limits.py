import pytest

from runtime.progress.tracker import STUCK
from runtime.snapshot import Snapshot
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


@pytest.mark.parametrize("period", [11, 24, 75])
def test_revisiting_the_same_sequence_of_screens_cannot_claim_success(period: int) -> None:
    class RotatingSession(BoardSession):
        def _read_front(self, heard: object) -> Snapshot:
            snapshot = super()._read_front(heard)
            snapshot.texts = [f"Page {len(self.ex.ran) % period}"]
            return snapshot

    steps = ["press #1"] * (3 * period)
    session = RotatingSession(Planner([*steps, "done"]), rounds=len(steps) + 1)

    report = session.handle("Try the controls", "en")

    assert report.error == STUCK
    assert not report.finished
    assert session.ex.ran == steps
