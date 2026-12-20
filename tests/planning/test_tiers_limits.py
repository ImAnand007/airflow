from __future__ import annotations

from runtime.longtask import COST_LIMIT, TIME_LIMIT, Budget

LIMITS = {"longest_s": 600, "most_usd": 0.5}


def budget() -> Budget:
    return Budget(3, 3, limits=LIMITS)


def test_the_note_names_the_time_ceiling_and_its_amount() -> None:
    assert budget().spent_note(600.0, 0.1) == TIME_LIMIT.format(seconds=600)


def test_the_note_names_the_cost_ceiling_and_its_amount() -> None:
    assert budget().spent_note(10.0, 0.5) == COST_LIMIT.format(dollars=0.5)


def test_the_note_agrees_with_the_check_on_which_ceiling_ended_the_task() -> None:
    spent = budget()

    assert spent.is_spent(601.0, 0.0)
    assert spent.spent_note(601.0, 0.0) == TIME_LIMIT.format(seconds=600)

    assert spent.is_spent(0.0, 0.6)
    assert spent.spent_note(0.0, 0.6) == COST_LIMIT.format(dollars=0.5)
