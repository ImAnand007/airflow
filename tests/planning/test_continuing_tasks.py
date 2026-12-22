from __future__ import annotations

import pytest

from runtime.closingbudget import closing_hint
from runtime.longtask import AutomaticTurns, Budget, COST_LIMIT, MOST_DOLLARS, MOST_STEPS
from runtime.session import Session
from tests.support.longtask_fakes import BoardSession, Planner


class ContinuingBoard(BoardSession):
    seeing = True

    def _budget(self, rounds: int) -> Budget:
        return Session._budget(self, rounds)


@pytest.mark.parametrize("directive", ["", "long\n"])
def test_progress_keeps_turns_and_pictures_available_past_the_initial_limits(directive: str) -> None:
    count = MOST_STEPS + 5
    planner = Planner([directive + "press #1"] + ["press #1"] * (count - 1) + ["done"])
    session = ContinuingBoard(planner)

    report = session.handle("win the game", "en", max_rounds=AutomaticTurns(4))

    assert report.finished and not report.error
    assert len(session.ex.ran) == count
    assert all(turn["picture"] for turn in planner.turns)
    assert len(planner.turns[-1]["history"]) < count


def test_a_caller_limit_still_wins_over_continuation() -> None:
    session = ContinuingBoard(Planner(["long\npress #1"] * 6))
    session.handle("win the game", "en", max_rounds=2)

    assert len(session.ex.ran) == 2


def test_progress_does_not_reset_the_total_cost() -> None:
    session = ContinuingBoard(Planner(["press #1"] * 20, cost=MOST_DOLLARS / 5))
    report = session.handle("win the game", "en", max_rounds=AutomaticTurns(2))

    assert report.error == COST_LIMIT.format(dollars=MOST_DOLLARS)
    assert len(session.ex.ran) < 6


def test_the_time_limit_is_renewed_only_by_observed_progress() -> None:
    budget = Budget(4, 4, automatic=True)
    initial = budget.longest_s
    budget.advance(2, True, elapsed=initial - 1, actions=1)
    budget.advance(3, False, elapsed=initial + 10, actions=2)

    assert not budget.is_spent(initial + 2, 0)
    assert budget.is_spent(2 * initial, 0)
    assert closing_hint(budget, budget.rounds) is None


def test_a_fresh_plan_after_three_different_stale_targets_can_act_once() -> None:
    from runtime.executor import STALE
    from runtime.replanwait import RoundState
    from runtime.session_types import Report
    from runtime.taskends import Ending, TaskEnds

    report = Report("en", "finish the game")
    ends = TaskEnds()
    history: list[str] = []
    for index in range(3):
        report.actions_at_fresh_replan = index
        report.not_run(f"press #{index + 2}", (STALE, ""), 0.0, "content")
        replan = ends.round_ended(Ending(report, history, RoundState(), True, True, False, True))
    assert replan and not report.error and history

    for index in range(10):
        report.actions_at_fresh_replan = len(report.actions)
        report.not_run(f"press #{index + 8}", (STALE, ""), 0.0, "content")
        ends.round_ended(Ending(report, history, RoundState(), True, True, False, True))
        if report.error:
            break
    assert report.error and not report.finished


def test_a_rejected_early_answer_does_not_survive_a_successful_move() -> None:
    from tests.planning.test_judging_completion import Judge, JudgedBoard

    planner = Planner(['answer "I can suggest a move."\ndone', 'press #1', 'done'])
    session = JudgedBoard(planner, Judge({"task_done": 0.1}), rounds=6)
    report = session.handle("win the game", "en", max_rounds=AutomaticTurns(6))

    assert session.ex.ran == ["press #1"]
    assert report.answer != "I can suggest a move."
