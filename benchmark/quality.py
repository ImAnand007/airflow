from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .comparison_report import fmt_number
from .paired import percentile


@dataclass(frozen=True)
class Quality:
    completion_ms: float | None
    steps: int | None
    ineffective: int | None
    confirmations: int | None
    false_activations: int | None


def quality_from(row: dict[str, object]) -> Quality:
    """Keep the completion clock and safety counters separate from first-action latency."""
    duration = _milliseconds(row.get("ms_done"))
    if duration is None and (seconds := _milliseconds(row.get("seconds"))) is not None:
        duration = seconds * 1000

    return Quality(
        duration, _count(row.get("steps")), _count(row.get("no_effect_steps")),
        _count(row.get("confirmations")), _count(row.get("false_activations")),
    )


def _milliseconds(number: object) -> float | None:
    if number is None:
        return None

    if type(number) not in (int, float) or not 0 <= number < math.inf:
        raise ValueError("invalid task duration")

    return float(number)


def _count(number: object) -> int | None:
    if number is None:
        return None

    if type(number) is not int or number < 0:
        raise ValueError("invalid task counter")

    return number


def _total(counts: Sequence[int | None]) -> str:
    if not counts or None in counts:
        return "-"

    return str(sum(count for count in counts if count is not None))


def quality_table(groups: dict[str, list[Quality]]) -> list[str]:
    """Include failed attempts and keep missing safety observations distinct from zero."""
    lines = [
        "", "## Duration and actions", "",
        "| Configuration | Total p50 ms | Total p90 ms | Steps | Ineffective | Confirmations | False activations |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, rows in groups.items():
        elapsed = [row.completion_ms for row in rows if row.completion_ms is not None]
        median = fmt_number(percentile(elapsed, 50))
        upper = fmt_number(percentile(elapsed, 90))
        counts = [
            _total([row.steps for row in rows]), _total([row.ineffective for row in rows]),
            _total([row.confirmations for row in rows]), _total([row.false_activations for row in rows]),
        ]
        lines.append(f"| {name} | {median} | {upper} | {' | '.join(counts)} |")

    return lines
