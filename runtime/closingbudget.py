from __future__ import annotations

from . import longtask

FINAL_ROUNDS = 3
CLOSING_HINT = "closing -> {turns} turn(s) remain before the task limit. Prefer finishing or stating what remains."


def configured_ceiling(budget: longtask.Budget) -> int:
    """Return the highest turn count this budget can reach under its configured limits."""
    limits = budget.limits
    configured = int(limits.get("rounds", longtask.LONG_ROUNDS))
    limited_by_time = int(budget.longest_s)

    return max(0, budget.rounds, min(configured, limited_by_time))


def remaining_turns(budget: longtask.Budget) -> int:
    """Return how many planner turns remain, including the current turn."""
    ceiling = configured_ceiling(budget)
    current_turn = max(1, budget.planner_turn)

    return max(0, ceiling - current_turn + 1)


def closing_hint(budget: longtask.Budget) -> str | None:
    """Return fixed closing guidance near the configured ceiling, or None when not needed."""
    if not (budget.long or budget.automatic):
        return None

    remaining = remaining_turns(budget)
    if not 1 <= remaining <= FINAL_ROUNDS:
        return None

    return CLOSING_HINT.format(turns=remaining)
