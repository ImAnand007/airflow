from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TypedDict

from .actions import parse_line
from .result import DONE

_BRAIN_CLAUSE = "@brain"
_IGNORED_STATUSES = ("noop", "skipped")


class ActionRecord(TypedDict, total=False):
    line: str | None
    status: str | None
    risk: str | None
    t: float


@dataclass(frozen=True)
class RunConditions:
    complete: bool
    fired: Mapping[int, str]
    acted: Mapping[int, bool]
    risky: bool
    error: str
    refused: bool
    misfires: Sequence[str]


@dataclass(frozen=True)
class RunLines:
    lines: tuple[str, ...]
    has_ids: bool
    is_clean: bool


def is_clean_request(conditions: RunConditions) -> bool:
    """Whether a request ran whole and may be repeated: every brain clause acted, nothing was
    risky, nothing failed or was refused, and there were no misfires."""
    every_clause_acted = conditions.complete and all(
        conditions.acted.get(index, False)
        for index, line in conditions.fired.items()
        if line == _BRAIN_CLAUSE
    )

    return (every_clause_acted and not conditions.risky and not conditions.error
            and not conditions.refused and not conditions.misfires)


def collect_run_lines(actions: Sequence[ActionRecord], is_clean: bool) -> RunLines:
    """Collect the carried out action lines in run order and whether they may run again."""
    lines: list[str] = []
    has_ids = False
    clean = is_clean

    for action in sorted(actions, key=lambda action: action.get("t", 0.0)):
        status = action.get("status")

        if status in _IGNORED_STATUSES:
            continue

        if status != DONE:
            clean = False
            continue

        line = str(action.get("line") or "")
        if not line:
            continue

        if action.get("risk"):
            clean = False

        if _names_element(line):
            has_ids = True

        lines.append(line)

    return RunLines(tuple(lines), has_ids, clean)


def _names_element(line: str) -> bool:
    parsed = parse_line(line)
    return parsed is not None and parsed.target is not None
