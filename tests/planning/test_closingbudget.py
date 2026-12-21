from __future__ import annotations

import pytest

from runtime import closingbudget, historyprivacy
from runtime.longtask import Budget


def long_budget(limits: dict[str, float] | None = None, *, automatic: bool = False) -> Budget:
    budget = Budget(40, 40, limits=limits or {"rounds": 40, "longest_s": 600, "most_usd": 0.5},
                    automatic=automatic)
    budget.long = not automatic

    return budget


def test_few_remaining_turns_return_the_fixed_planner_hint() -> None:
    budget = long_budget()
    budget.planner_turn = 38

    expected = closingbudget.CLOSING_HINT.format(turns=3)
    assert closingbudget.closing_hint(budget) == expected
    assert budget.closing_hint() == expected


@pytest.mark.parametrize(("planner_turn", "remaining"), [(41, 0), (40, 1), (39, 2), (38, 3), (37, 4)])
def test_closing_hint_starts_only_within_the_final_few_rounds(planner_turn: int, remaining: int) -> None:
    budget = long_budget()
    budget.planner_turn = planner_turn

    hint = closingbudget.closing_hint(budget)

    if 1 <= remaining <= closingbudget.FINAL_ROUNDS:
        assert hint == closingbudget.CLOSING_HINT.format(turns=remaining)
    else:
        assert hint is None


def test_adaptive_initial_allowance_is_not_cut_short_before_the_configured_ceiling() -> None:
    budget = long_budget({"rounds": 40, "longest_s": 600}, automatic=True)
    budget.rounds = 16
    budget.planner_turn = 14

    assert closingbudget.closing_hint(budget) is None

    budget.planner_turn = 38
    assert closingbudget.closing_hint(budget) == closingbudget.CLOSING_HINT.format(turns=3)


def test_configured_ceiling_uses_both_round_and_time_limits() -> None:
    by_rounds = Budget(1, 1, long=True, limits={"rounds": 10, "longest_s": 600, "most_usd": 0.5})
    by_rounds.planner_turn = 8
    by_time = Budget(1, 1, long=True, limits={"rounds": 300, "longest_s": 8.0, "most_usd": 0.5})
    by_time.planner_turn = 6

    assert closingbudget.closing_hint(by_rounds) == closingbudget.CLOSING_HINT.format(turns=3)
    assert closingbudget.closing_hint(by_time) == closingbudget.CLOSING_HINT.format(turns=3)


def test_fixed_max_rounds_limit_gets_no_closing_hint() -> None:
    budget = Budget(4, 4, limits={"rounds": 300, "longest_s": 1800, "most_usd": 1.0})
    budget.planner_turn = 4

    assert closingbudget.closing_hint(budget) is None


def test_closing_hint_leaves_the_budget_and_its_deadlines_unchanged() -> None:
    budget = long_budget()
    budget.planner_turn = 38
    budget.wait_deadline_s = 12.5
    budget.wait_remaining_s = 1.25
    budget.waits = 2
    before = (budget.rounds, budget.pictures, budget.long, budget.automatic, budget.planner_turn,
              budget.wait_deadline_s, budget.wait_remaining_s, budget.waits, budget.longest_s,
              budget.most_usd, dict(budget.limits))

    closingbudget.closing_hint(budget)

    after = (budget.rounds, budget.pictures, budget.long, budget.automatic, budget.planner_turn,
             budget.wait_deadline_s, budget.wait_remaining_s, budget.waits, budget.longest_s,
             budget.most_usd, dict(budget.limits))
    assert after == before
    assert not budget.is_spent(1.0, 0.1) and budget.is_spent(600.0, 0.1)
    assert budget.spent_note(600.0, 0.1) == "the request reached its time limit of 600 seconds"


def test_closing_hint_leaks_no_cost_and_does_not_authorize_the_model() -> None:
    cheap = long_budget({"rounds": 40, "longest_s": 600, "most_usd": 0.01})
    rich = long_budget({"rounds": 40, "longest_s": 600, "most_usd": 999.0})
    cheap.planner_turn = rich.planner_turn = 38

    hint = closingbudget.closing_hint(cheap)

    assert hint == closingbudget.closing_hint(rich)
    assert hint is not None
    assert not any(word in hint.lower() for word in ("$", "usd", "dollar", "cost", "second", "may", "allow"))


def test_projection_adds_the_hint_in_controls_private_and_windowed_views() -> None:
    budget = long_budget()
    budget.planner_turn = 38
    hint = closingbudget.CLOSING_HINT.format(turns=3)
    raw = ['type #1 "secret words"', *[f"press #{index}" for index in range(1, 100)]]
    projection = historyprivacy.PlannerHistory(raw, controls=True)

    controls = projection.view(windowed=True, budget=budget)
    private = projection.view(private=True, budget=budget)

    assert controls[-1] == hint and not any("secret" in line for line in controls)
    assert private == [hint]
    assert historyprivacy.safe_controls_line(hint) == hint
    assert raw[-1] == "press #99" and hint not in raw


def test_projection_without_a_budget_or_budget_store_keeps_the_plain_view() -> None:
    history = ["press #1"]

    assert historyprivacy.planner_history(history, controls=True) == history
    assert historyprivacy.PlannerHistory(list(history), controls=False).view() == history


def test_planner_history_helper_passes_the_budget_to_the_projection() -> None:
    budget = long_budget()
    budget.planner_turn = 40
    hint = closingbudget.CLOSING_HINT.format(turns=1)

    view = historyprivacy.planner_history(["press #1"], controls=True, budget=budget)

    assert view == ["press #1", hint]


def test_projection_can_hold_the_budget_across_views_without_duplicating_the_hint() -> None:
    budget = long_budget()
    budget.planner_turn = 38
    hint = closingbudget.CLOSING_HINT.format(turns=3)
    projection = historyprivacy.PlannerHistory(["press #1"], controls=False, budget=budget)

    first = projection.view()
    first.append("modified")
    second = projection.view()

    assert first == ["press #1", hint, "modified"]
    assert second == ["press #1", hint]
    assert projection.view(private=True) == [hint]
