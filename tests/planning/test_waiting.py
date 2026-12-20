from __future__ import annotations

from runtime import longtask
from runtime.safety import StopFlag

from tests.support.longtask_fakes import BoardSession, Planner, Quiet


class Stopping(Quiet):
    def __init__(self, stop: StopFlag, after: int) -> None:
        super().__init__()
        self.stop, self.after = stop, after

    def pump(self, seconds: float) -> None:
        """Pump and, once the person has waited long enough, stop the task as if they had."""
        super().pump(seconds)
        if len(self.pumped) >= self.after:
            self.stop.set()


def test_a_long_task_keeps_waiting_for_a_slow_opponent() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 50)
    session = BoardSession(planner, rounds=8)
    session.reader = Stopping(session.ex.stop, after=8)

    report = session.handle("play a game", "en")

    assert report.stopped and not report.error and not report.finished
    assert len(planner.turns) > 4


def test_a_long_task_does_not_ask_the_planner_again_while_the_screen_is_unchanged() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 10)
    session = BoardSession(planner)
    session.advancing = False
    session.reader = Stopping(session.ex.stop, after=5)

    report = session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert report.stopped and len(planner.turns) == 2


def test_a_long_task_waits_longer_each_time_up_to_a_ceiling() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "wait_backoff": 2.0, "wait_ceiling_s": 4.0})
    budget.lengthen()

    seconds = [budget.wait() for _ in range(6)]

    assert seconds == [1.0, 2.0, 4.0, 4.0, 4.0, 4.0]


def test_a_wait_never_overflows_a_backoff_that_grows_faster_than_the_ceiling() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "wait_backoff": 1.0e+100, "wait_ceiling_s": 16.0})
    budget.lengthen()

    seconds = [budget.wait() for _ in range(6)]

    assert seconds == [1.0, 16.0, 16.0, 16.0, 16.0, 16.0]


def test_an_ordinary_task_still_gives_up_after_its_consecutive_waits() -> None:
    budget = longtask.Budget(4, 16, limits={"wait_s": 1.0, "most_waits": 2})

    seconds = [budget.wait() for _ in range(3)]

    assert seconds == [1.0, 1.0, None]


def test_the_shipped_long_task_limits_name_the_wait_backoff() -> None:
    limits = longtask.settings()

    assert float(limits["wait_backoff"]) > 1
    assert float(limits["wait_ceiling_s"]) >= float(limits["wait_s"])
