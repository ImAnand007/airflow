from __future__ import annotations

import re
from dataclasses import dataclass

from .. import safety
from ..actiontext import escape
from ..actions import Action, ParseError, parse_line
from ..grounding import words
from ..lang import WORD_PATTERN
from ..snapshot import Element, Snapshot
from .schema import ELEMENT_VERBS, OPENING_VERBS, Routine, RoutineStep

_REQUEST_WORD = re.compile(WORD_PATTERN)


@dataclass(frozen=True)
class Replay:
    lines: tuple[str, ...]
    completed: int
    handed_back: bool


def replay(routine: Routine, snapshot: Snapshot, request: str = "") -> Replay:
    """Resolve a routine against the screen in front and give the action lines to run.

    A step resolves when exactly one enabled element matches its role and label, when a typed
    step's ordinal names a word of `request`, or when a key or opening step carries its value.
    The first step that does not resolve stops the run: the lines so far and a hand-back to the
    planner are returned.

    Args:
        routine: The saved routine.
        snapshot: The screen the run starts on.
        request: The words a typed step indexes into; the routine name when empty.

    Returns:
        The action lines, how many steps completed, and whether the planner takes over.
    """
    text = request.strip() or routine.name
    request_words = _request_words(text)
    lines: list[str] = []
    for step in routine.steps:
        line = _line(step, snapshot, request_words)
        if line is None:
            return Replay(tuple(lines), len(lines), True)
        lines.append(line)
    return Replay(tuple(lines), len(lines), False)


def replay_one(step: RoutineStep, snapshot: Snapshot, request: str) -> str | None:
    """Resolve one step of a routine against the current screen.

    Args:
        step: The step to resolve.
        snapshot: The current screen.
        request: The words a typed step indexes into.

    Returns:
        The action line, or None when the step could not resolve.
    """
    return _line(step, snapshot, _request_words(request.strip()))


def verify(step: RoutineStep, snapshot: Snapshot, line: str) -> bool:
    """Whether a resolved step may run on this screen, right before it is dispatched.

    A recorded step was saved only while it carried no local risk, so a risk on this screen is
    one it did not have when it was recorded, and the step does not run.

    Args:
        step: The step as it was recorded.
        snapshot: The screen the step would run on.
        line: The action line that resolved for this screen.

    Returns:
        True only when the line acts on the recorded control and carries no local risk.
    """
    try:
        action = parse_line(line)
    except ParseError:
        return False
    if action is None:
        return False
    if step.verb != "key" and step.verb not in OPENING_VERBS and not _target_is_recorded(step, snapshot, action):
        return False
    return safety.classify(action, snapshot) is None


def _target_is_recorded(step: RoutineStep, snapshot: Snapshot, action: Action) -> bool:
    element = snapshot.get(action.target) if action.target is not None else None
    if element is None:
        return False
    role, label = (step.target_role, step.target_label) if step.verb == "type" else (step.role, step.label)
    return bool(role) and bool(label) and element.kind == role and words(element.label) == words(label)


def _request_words(text: str) -> list[str]:
    """The words of a request as said, accents kept, so a typed step types them back."""
    return _REQUEST_WORD.findall(text)


def _line(step: RoutineStep, snapshot: Snapshot, request_words: list[str]) -> str | None:
    line = _candidate(step, snapshot, request_words)
    if line is None:
        return None
    try:
        parsed = parse_line(line)
    except ParseError:
        return None
    return line if parsed is not None and parsed.verb == step.verb else None


def _candidate(step: RoutineStep, snapshot: Snapshot, request_words: list[str]) -> str | None:
    if step.is_handback():
        return None
    if step.verb == "type":
        return _typed_line(step, snapshot, request_words)
    if step.verb in ELEMENT_VERBS:
        element = _resolve(step.role, step.label, snapshot)
        return None if element is None else f"{step.verb} #{element.id}"
    if step.verb == "key":
        return f"key {step.text}" if step.text else None
    if step.verb in OPENING_VERBS:
        tab = " tab" if step.opens_in_new_tab else ""
        return f'{step.verb} "{escape(step.text)}"{tab}' if step.text else None
    return None


def _typed_line(step: RoutineStep, snapshot: Snapshot, request_words: list[str]) -> str | None:
    if step.ordinal < 1 or step.ordinal > len(request_words) or not step.target_role or not step.target_label:
        return None
    word = escape(request_words[step.ordinal - 1])
    target = _resolve(step.target_role, step.target_label, snapshot)
    return f'type #{target.id} "{word}"' if target is not None else None


def _resolve(role: str, label: str, snapshot: Snapshot) -> Element | None:
    wanted = words(label)
    matches = [element for element in snapshot.elements
               if element.enabled and not element.offscreen and element.kind == role
               and words(element.label) == wanted]
    return matches[0] if len(matches) == 1 else None
