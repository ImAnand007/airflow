from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from . import controlaction
from .actions import Action
from .fast import BRAIN, Step
from .safety import classify
from .snapshot import Element, Snapshot

TEXT, SEND = "text", "send"


class Command(Protocol):
    pre_snap: Snapshot | None

    def _screen(self) -> Snapshot: ...


def is_missing(live: Command, steps: Sequence[Step]) -> bool:
    """Whether a step writes or sends and the window the request was said over has nowhere to do it."""
    needed = [step.needs for step in steps if step.needs]

    return bool(needed) and not all(is_there(need, live.pre_snap or live._screen()) for need in needed)


def is_there(need: str, front: Snapshot) -> bool:
    """Whether a text has the keyboard, and one whose Enter sends it when that is what is needed."""
    if _text_with_keyboard(front) is None:
        return False

    return need != SEND or _is_sent_by_enter(front)


def leave_open(live: Command, steps: list[Step]) -> list[Step]:
    """The steps with the writing left to the planner, which finds where it goes, when nothing on screen takes it."""
    if not is_missing(live, steps):
        return steps

    return [replace(step, status=BRAIN, recipe=(), needs="") if step.needs else step for step in steps]


def _text_with_keyboard(front: Snapshot) -> Element | None:
    return next((element for element in front.elements
                 if element.focused and controlaction.is_editable_text(element)), None)


def _is_sent_by_enter(front: Snapshot) -> bool:
    risk = classify(Action("key", text="enter"), front)

    return risk is not None and risk.kind == "send"
