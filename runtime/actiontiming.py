from __future__ import annotations

from collections.abc import Iterable, Mapping

from .actions import VERBS
from .result import DONE

NON_EFFECT_VERBS = frozenset({
    "draw",
    "note",
    "erase",
    "confirm",
    "done",
    "wait",
    "read",
    "look",
    "answer",
    "long",
    "list_folder",
})
EFFECT_VERBS = frozenset(VERBS) - NON_EFFECT_VERBS


def extract_verb(line: str) -> str:
    """Extract the leading verb of an action line without reading its arguments."""
    parts = line.split(None, 1)
    if not parts:
        return ""

    return parts[0]


def is_effective_action(status: str, verb: str, source: str | None = None) -> bool:
    """Whether an action succeeded and changed something outside the overlay.

    Args:
        status: Result status of the action.
        verb: Canonical action verb.
        source: Where the action came from, when known.

    Returns:
        True for a done action with an effect that is not remembered.
    """
    if status != DONE or source == "memory":
        return False

    return verb in EFFECT_VERBS


def _effective_start(action: Mapping[str, object]) -> float | None:
    if action.get("status") != DONE or action.get("source") == "memory":
        return None

    line = action.get("line")
    if not isinstance(line, str) or not is_effective_action(DONE, extract_verb(line)):
        return None

    start = action.get("t")
    if isinstance(start, bool) or not isinstance(start, (int, float)):
        return None

    return float(start)


def first_effective_start(actions: Iterable[Mapping[str, object]]) -> float | None:
    """Return the earliest start time of a successful action with an effect.

    Args:
        actions: Recorded action entries with line, status, source and t.

    Returns:
        Earliest start time in milliseconds, or None when no effective action succeeded.
    """
    starts: list[float] = []
    for action in actions:
        start = _effective_start(action)
        if start is not None:
            starts.append(start)

    return min(starts) if starts else None
