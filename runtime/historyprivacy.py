from __future__ import annotations

import re
from collections.abc import Iterable

from . import closingbudget, longtask, look
from .actions import VERBS, Action, ParseError, parse_line
from .progress import tracker

_SEPARATOR = "   -> "
READ_HINT = "read   -> the text is in the notes"
LOOK_HINTS = tuple(
    f"look   -> {text}" for text in (look.ATTACHED, look.NOT_TAKEN, look.TURNED_OFF)
)
_PROGRESS_HINTS = frozenset((
    tracker.NO_EFFECT,
    tracker.UNKNOWN,
    tracker.REJECTED,
    "The requested effect is unverified. Inspect the result before declaring success.",
    "Nothing has been done yet. Run the action the request needs, or answer why it cannot be done.",
    "A new document window appeared.",
    "The window or dialog changed.",
    "The window title changed. Inspect the latest window.",
    "Visible text changed. Check the latest text for the result or a rejection.",
    "A menu item changed state. Inspect the latest controls.",
    "A slider or stepper changed. Check its new value before continuing.",
    "Controls or their state changed. Inspect the latest controls.",
    "The drawing changed. Inspect the new picture before continuing.",
))
_SAFE_HINTS = frozenset((READ_HINT, *LOOK_HINTS, *_PROGRESS_HINTS))
_HINT_TEMPLATES = (
    longtask.WAITED, longtask.LENGTHENED, longtask.EARLIER, tracker.CYCLE, closingbudget.CLOSING_HINT,
)
_HINT_ONLY_VERBS = frozenset(("look", "long", "read", "wait"))
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
_DIGITS = "[0-9]{1,9}"


def _compile_template(template: str) -> tuple[re.Pattern[str], tuple[str, ...]]:
    pieces = _PLACEHOLDER.split(template)
    names = tuple(pieces[1::2])
    pattern = "".join(
        re.escape(piece) if index % 2 == 0 else f"(?P<g{index}>{_DIGITS})"
        for index, piece in enumerate(pieces)
    )
    return re.compile(pattern), names


_COMPILED_HINTS = tuple((template, *_compile_template(template)) for template in _HINT_TEMPLATES)


def _safe_hint(line: str) -> str | None:
    if line in _SAFE_HINTS:
        return line

    for template, pattern, names in _COMPILED_HINTS:
        match = pattern.fullmatch(line)
        if match is None:
            continue
        numbers = {name: int(number) for name, number in zip(names, match.groups(), strict=True)}
        hint = template.format(**numbers)
        if hint == line:
            return hint

    return None


def _action_prefix(line: str) -> tuple[str, bool]:
    in_quote = False
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_quote and character == "\\":
            escaped = True
            continue
        if character == '"':
            in_quote = not in_quote
            continue
        if not in_quote and line.startswith(_SEPARATOR, index):
            return line[:index], True

    return line, False


def _safe_action(action: Action) -> str:
    parts = [action.verb]
    if action.target is not None:
        parts.append(f"#{action.target}")
    if action.verb == "drag" and action.target2 is not None:
        parts.append(f"#{action.target2}")

    return " ".join(parts)


def _safe_action_line(line: str) -> tuple[str, bool] | None:
    if "\n" in line or "\r" in line:
        return None

    prefix, has_hint = _action_prefix(line)
    text = prefix.strip()
    if not text:
        return None

    try:
        action = parse_line(text)
    except ParseError:
        return None
    if action is None:
        return None
    if has_hint and action.verb in _HINT_ONLY_VERBS:
        return None

    return _safe_action(action), False


def _classify(line: str) -> tuple[str, bool] | None:
    if line == tracker.COUNTER_CHANGED:
        return tracker.COUNTER_CHANGED, True

    hint = _safe_hint(line)
    if hint is not None:
        return hint, True

    return _safe_action_line(line)


def safe_controls_line(line: str) -> str | None:
    """Reduce one history line to safe action ids or an exact runtime hint, or None."""
    if not isinstance(line, str):
        return None

    classified = _classify(line)

    return None if classified is None else classified[0]


def redact_history(history: Iterable[str]) -> list[str]:
    """Return the controls-only history, dropping unsafe, malformed and unknown lines."""
    return [safe for line in history if (safe := safe_controls_line(line)) is not None]


def planner_history(
    history: Iterable[str],
    *,
    controls: bool,
    hidden_before: int = 0,
    private: bool = False,
    budget: longtask.Budget | None = None,
) -> list[str]:
    """Build the planner-facing copy of a raw local history without rewriting the local list.

    Args:
        history: Raw local history, kept intact for local loop prevention.
        controls: Whether the cloud planner sees only control names and ids.
        hidden_before: Leading raw lines hidden forever after a private front.
        private: Whether this turn is on a private front, hiding every leading action line.
        budget: Optional task budget that adds fixed closing guidance near its ceiling.

    Returns:
        A new list holding only the lines this planner may see.
    """
    projection = PlannerHistory(list(history), controls=controls, budget=budget)
    return projection.view(hidden_before=hidden_before, private=private)


class PlannerHistory:
    def __init__(self, history: list[str], *, controls: bool, budget: longtask.Budget | None = None) -> None:
        self._history = history
        self._controls = controls
        self._budget = budget
        self._hidden_before = 0
        self._processed = 0
        self._visible: list[str] = []
        self._completed: dict[int, str] = {}
        self._visible_verbs: dict[int, str] = {}

    def append_result(self, line: str, completed: str | None) -> None:
        """Record a completion by the actual verb, never by parsing the log."""
        if completed in VERBS:
            self._completed[len(self._history)] = completed

        self._history.append(line)

    def view(self, *, private: bool = False, hidden_before: int = 0, windowed: bool = False,
             budget: longtask.Budget | None = None) -> list[str]:
        """Show only allowed lines, optionally summarizing records and adding closing guidance."""
        visible = self._extend(private, hidden_before)
        if windowed:
            visible = longtask.shown(visible, completed=self._visible_verbs)
        active_budget = budget if budget is not None else self._budget
        hint = closingbudget.closing_hint(active_budget) if active_budget is not None else None
        if hint is None or (visible and visible[-1] == hint):
            return visible

        return [*visible, hint]

    def _extend(self, private: bool, hidden_before: int) -> list[str]:
        """Project an append-only session log. Only the final wait can be replaced."""
        size = len(self._history)
        boundary = size if private else min(hidden_before, size)
        if boundary > self._hidden_before:
            self._hidden_before = boundary
            self._processed = 0
            self._visible.clear()
            self._visible_verbs.clear()
            self._completed = {key: verb for key, verb in self._completed.items() if key >= boundary}

        while self._processed < size:
            index = self._processed
            line = self._history[index]
            projected = self._project(index, line)
            if index == size - 1 and longtask.is_wait(line):
                return [*self._visible, projected] if projected is not None else self._visible.copy()

            if projected is not None and index in self._completed:
                self._visible_verbs[len(self._visible)] = self._completed[index]
            if projected is not None:
                self._visible.append(projected)

            self._processed += 1

        return self._visible.copy()

    def _project(self, index: int, line: str) -> str | None:
        if not isinstance(line, str):
            return None
        if index < self._hidden_before:
            return _safe_hint(line)

        return safe_controls_line(line) if self._controls else line
