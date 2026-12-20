from __future__ import annotations

from dataclasses import dataclass

from ..lang import fold

MAX_NAME_CHARACTERS = 40
MAX_STEPS = 40
MAX_LABEL_CHARACTERS = 120

PLANNER = "planner"
ELEMENT_VERBS = frozenset({"press", "open", "menu", "focus"})
OPENING_VERBS = frozenset({"open_app", "open_url"})
SAFE_KEYS = frozenset({"cmd+l", "cmd+n", "cmd+t", "enter"})


@dataclass(frozen=True)
class RoutineStep:
    verb: str
    role: str = ""
    label: str = ""
    text: str = ""
    ordinal: int = 0

    def is_handback(self) -> bool:
        """Whether this step gives the rest of the run back to the planner."""
        return self.verb == PLANNER


@dataclass(frozen=True)
class Routine:
    name: str
    app: str
    place: str
    lang: str
    steps: tuple[RoutineStep, ...]
    made: str = ""
    last: str = ""


def fold_name(name: str) -> str:
    """The folded, single-spaced key a routine is saved and looked up by."""
    return " ".join(fold(name).split())
