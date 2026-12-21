from __future__ import annotations

from runtime import longtask, taskends
from runtime.executor import DONE, STALE, Result
from runtime.longtask import AutomaticTurns, Budget
from runtime.taskends import DEFAULT_UNFINISHED

from tests.support.longtask_fakes import BoardSession, Hands, Planner


class StaleFirst(Hands):
    def run(self, action, snap, lang, wait=True):
        """Dropped as stale the first time, so the planner gets a round with nothing run."""
        self.ran.append(action.line())
        if len(self.ran) == 1:
            return Result(STALE, action.line(), "the element changed during the action")
        return Result(DONE, action.line())


class QuickBoard(BoardSession):
    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures,
                      limits={"wait_s": 0.5, "wait_budget_s": 1.0, "most_waits": 30})


def test_a_one_shot_task_does_not_wait_the_long_backoff_after_a_stale_line() -> None:
    planner = Planner(["press #1"] + ["wait"] * 20)
    session = BoardSession(planner)
    session.ex = StaleFirst()

    report = session.handle("find it and note it", "en", max_rounds=AutomaticTurns(16))

    assert report.error == longtask.NOTHING_CAME
    assert report.answer == DEFAULT_UNFINISHED
    assert sum(session.reader.pumped) == 0.0


def test_an_activity_does_not_wait_the_long_backoff_after_a_stale_line() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 20)
    session = BoardSession(planner)
    session.ex = StaleFirst()

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(16))

    assert report.error == longtask.NOTHING_CAME
    assert sum(session.reader.pumped) == 0.0


def test_a_long_task_waiting_for_the_other_side_still_backs_off() -> None:
    planner = Planner(["long\npress #1"] + ["wait"] * 40)
    session = BoardSession(planner)

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(16))

    assert report.error == longtask.NOTHING_CAME
    assert sum(session.reader.pumped) == longtask.WAIT_CEILING_SECONDS * longtask.idle_wait_limit()
    assert len(planner.turns) >= 4


def test_a_short_wait_task_ends_when_its_no_change_budget_is_spent() -> None:
    planner = Planner(["wait"] * 20)
    session = QuickBoard(planner)

    report = session.handle("open the", "en", max_rounds=AutomaticTurns(16))

    assert report.error == longtask.NOTHING_CAME
    assert sum(session.reader.pumped) == 1.0
    assert len(planner.turns) == 4


def test_a_round_that_ran_an_action_starts_the_no_change_budget_again() -> None:
    planner = Planner(["wait", "wait", "press #1", "wait", "wait", "wait"])
    session = QuickBoard(planner)

    report = session.handle("open the", "en", max_rounds=AutomaticTurns(16))

    assert session.ex.ran == ["press #1"]
    assert report.error == longtask.NOTHING_CAME
    assert sum(session.reader.pumped) == 2.0


def test_the_reason_a_wait_brought_nothing_is_localized() -> None:
    assert taskends.nothing_came("en") == longtask.NOTHING_CAME
    assert taskends.nothing_came("es") == "no cambió nada mientras esperaba"
