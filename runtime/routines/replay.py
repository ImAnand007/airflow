from __future__ import annotations

from dataclasses import dataclass

from ..actiontext import escape
from ..grounding import words
from ..snapshot import Element, Snapshot
from .schema import ELEMENT_VERBS, OPENING_VERBS, Routine, RoutineStep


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
    request_words = words(text).split()
    lines: list[str] = []
    for step in routine.steps:
        line = _line(step, snapshot, request_words)
        if line is None:
            return Replay(tuple(lines), len(lines), True)
        lines.append(line)
    return Replay(tuple(lines), len(lines), False)


def _line(step: RoutineStep, snapshot: Snapshot, request_words: list[str]) -> str | None:
    if step.is_handback():
        return None
    if step.verb == "type":
        return _typed_line(step.ordinal, request_words)
    if step.verb in ELEMENT_VERBS:
        element = _resolve(step.role, step.label, snapshot)
        return None if element is None else f"{step.verb} #{element.id}"
    if step.verb == "key":
        return f"key {step.text}" if step.text else None
    if step.verb in OPENING_VERBS:
        return f'{step.verb} "{escape(step.text)}"' if step.text else None
    return None


def _typed_line(ordinal: int, request_words: list[str]) -> str | None:
    if ordinal < 1 or ordinal > len(request_words):
        return None
    return f'type "{escape(request_words[ordinal - 1])}"'


def _resolve(role: str, label: str, snapshot: Snapshot) -> Element | None:
    wanted = words(label)
    matches = [element for element in snapshot.elements
               if element.enabled and not element.offscreen and element.kind == role
               and words(element.label) == wanted]
    return matches[0] if len(matches) == 1 else None
