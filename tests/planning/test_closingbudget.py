from __future__ import annotations

import pytest

from runtime import closingbudget
from runtime.longtask import Budget


def long_budget(limits: dict[str, float] | None = None, *, automatic: bool = False) -> Budget:
    budget = Budget(40, 40, limits=limits or {"rounds": 40, "longest_s": 600, "most_usd": 0.5},
                    automatic=automatic)
    budget.long = not automatic

    return budget


def test_few_remaining_turns_return_the_fixed_planner_hint() -> None:
    budget = long_budget()

    expected = closingbudget.CLOSING_HINT.format(turns=3)
    assert closingbudget.closing_hint(budget, 38) == expected


@pytest.mark.parametrize(("turn", "remaining"), [(0, 40), (1, 40), (37, 4), (38, 3), (39, 2), (40, 1), (41, 0)])
def test_closing_hint_starts_only_within_the_final_few_rounds(turn: int, remaining: int) -> None:
    budget = long_budget()

    hint = closingbudget.closing_hint(budget, turn)

    if 1 <= remaining <= closingbudget.FINAL_ROUNDS:
        assert hint == closingbudget.CLOSING_HINT.format(turns=remaining)
    else:
        assert hint is None


def test_closing_hint_uses_the_actual_turn_instead_of_the_stored_planner_turn() -> None:
    budget = long_budget()
    budget.planner_turn = 1

    assert closingbudget.closing_hint(budget, 38) == closingbudget.CLOSING_HINT.format(turns=3)
    assert closingbudget.closing_hint(budget, 1) is None
    assert budget.planner_turn == 1


def test_adaptive_initial_allowance_is_not_cut_short_before_the_configured_ceiling() -> None:
    budget = long_budget({"rounds": 40, "longest_s": 600}, automatic=True)
    budget.rounds = 16

    assert closingbudget.closing_hint(budget, 14) is None
    assert closingbudget.closing_hint(budget, 38) == closingbudget.CLOSING_HINT.format(turns=3)


def test_configured_ceiling_uses_both_round_and_time_limits() -> None:
    by_rounds = Budget(1, 1, long=True, limits={"rounds": 10, "longest_s": 600, "most_usd": 0.5})
    by_time = Budget(1, 1, long=True, limits={"rounds": 300, "longest_s": 8.0, "most_usd": 0.5})

    assert closingbudget.closing_hint(by_rounds, 8) == closingbudget.CLOSING_HINT.format(turns=3)
    assert closingbudget.closing_hint(by_time, 6) == closingbudget.CLOSING_HINT.format(turns=3)


def test_fixed_max_rounds_limit_gets_no_closing_hint() -> None:
    budget = Budget(4, 4, limits={"rounds": 300, "longest_s": 1800, "most_usd": 1.0})

    assert closingbudget.closing_hint(budget, 4) is None
    assert closingbudget.closing_hint(budget, 1) is None


def test_closing_hint_leaves_the_budget_and_its_deadlines_unchanged() -> None:
    budget = long_budget()
    budget.planner_turn = 38
    budget.wait_deadline_s = 12.5
    budget.wait_remaining_s = 1.25
    budget.waits = 2
    before = (budget.rounds, budget.pictures, budget.long, budget.automatic, budget.planner_turn,
              budget.wait_deadline_s, budget.wait_remaining_s, budget.waits, budget.longest_s,
              budget.most_usd, dict(budget.limits))

    closingbudget.closing_hint(budget, 38)

    after = (budget.rounds, budget.pictures, budget.long, budget.automatic, budget.planner_turn,
             budget.wait_deadline_s, budget.wait_remaining_s, budget.waits, budget.longest_s,
             budget.most_usd, dict(budget.limits))
    assert after == before
    assert not budget.is_spent(1.0, 0.1) and budget.is_spent(600.0, 0.1)
    assert budget.spent_note(600.0, 0.1) == "the request reached its time limit of 600 seconds"


def test_closing_hint_leaks_no_cost_controls_or_private_data() -> None:
    cheap = long_budget({"rounds": 40, "longest_s": 600, "most_usd": 0.01})
    rich = long_budget({"rounds": 40, "longest_s": 600, "most_usd": 999.0})
    cheap.private_wait_signature = 12345
    rich.private_wait_signature = 67890

    hint = closingbudget.closing_hint(cheap, 38)

    assert hint == closingbudget.closing_hint(rich, 38)
    assert hint is not None
    assert not any(word in hint.lower() for word in
                   ("$", "usd", "dollar", "cost", "second", "may", "allow", "private", "secret", "#", "12345"))
