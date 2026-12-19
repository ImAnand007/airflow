from collections.abc import Iterable


def total_if_complete[Number: (int, float)](measurements: Iterable[Number | None]) -> Number | None:
    """Return a total only when every contributing measurement is available."""
    total = None
    for measurement in measurements:
        if measurement is None:
            return None

        total = measurement if total is None else total + measurement

    return total


def count_no_effect_steps(reports: Iterable[object]) -> int | None:
    """Count steps tracked by the session reports for one utterance."""
    return total_if_complete(getattr(report, "no_effect_steps", None) for report in reports)


def format_cost(cost_in_dollars: float | None) -> str:
    """Keep the usual four decimals unless they would lose precision."""
    if cost_in_dollars is None:
        return "-"

    rounded = f"{cost_in_dollars:.4f}"

    return "$" + (rounded if float(rounded) == cost_in_dollars else str(cost_in_dollars))
