from __future__ import annotations

from runtime import longtask
from runtime.longtask import AutomaticTurns, Budget

from tests.support.longtask_fakes import BoardSession, Planner, board


def waiting_budget() -> Budget:
    return Budget(10, 10, long=True, limits={"wait_s": 1.0, "wait_ceiling_s": 0.5}, automatic=True,
                  clock=lambda: 0.0)


def spend_the_ceiling(budget: Budget) -> None:
    budget.poll_wait(0.5)
    assert budget.poll_wait(0.5) is None


def test_a_task_that_only_waits_and_sees_no_change_ends_with_nothing_changed() -> None:
    planner = Planner(["wait"] * 20)
    session = BoardSession(planner, rounds=40)
    session.advancing = False

    report = session.handle("play a game", "en", max_rounds=AutomaticTurns(40))

    assert report.error == longtask.NOTHING_CAME and not report.finished
    assert len(planner.turns) >= longtask.idle_wait_limit()


def test_waits_that_spend_their_ceiling_with_nothing_new_end_the_task() -> None:
    budget = waiting_budget()
    spent = 0
    for turn in range(1, longtask.idle_wait_limit() + 2):
        budget.advance(turn, False)
        if budget.begin_wait() is None:
            break
        spent += 1
        budget.advance(turn + 1, False)
        spend_the_ceiling(budget)

    assert spent == longtask.idle_wait_limit()
    assert budget.begin_wait() is None


def test_a_wait_that_saw_a_change_is_not_counted() -> None:
    budget = waiting_budget()
    budget.advance(1, False)
    assert budget.begin_wait() is not None
    budget.advance(2, False)
    budget.remember_private_wait(0, lambda _: board(), True)
    changed = board()
    changed.texts = ["Counter: 1"]
    budget.private_screen(changed)

    assert budget.poll_wait(0.5) is None
    assert budget.begin_wait() is not None and budget.idle_waits == 0
