from __future__ import annotations

from dataclasses import dataclass, field, replace

from .jottings import Jottings
from .leftset import LeftSet
from .longtask import WAITED
from .progress.answered import SAID
from .progress.messages import CHANGES, NO_EFFECT, UNKNOWN
from .relevance import named_menu
from .snapshot import Snapshot

LONG_TASK = "long   ->"
LOOKS_ONLY = ("look   ->", "wait   ->", LONG_TASK, SAID)
OVERTAKEN = CHANGES | {NO_EFFECT, UNKNOWN}      # what the change that arrived later makes out of date
WAITED_ONCE = WAITED.format(n=1)
TURNS_WITH_MENUS = 2          # in a row in one app; the menu bar is often the longest part of a turn


@dataclass
class Briefing:
    request: str = ""
    app: str = ""
    turns: int = 0
    left: LeftSet = field(default_factory=LeftSet)
    jottings: Jottings = field(default_factory=Jottings)

    def seen(self, snapshot: Snapshot) -> Snapshot:
        """Take in a read between two planner turns and give it back."""
        self.left.see(snapshot)

        return snapshot

    def notes(self, snapshot: Snapshot) -> list[str]:
        """What earlier places were left holding and what the planner wrote down, on the turn planned on this read."""
        self.left.see(snapshot)

        return self.left.notes() + self.jottings.notes()

    def screen(self, snapshot: Snapshot, history: list[str]) -> Snapshot:
        """The screen a planner is told, without the menu bar once it was listed and the steps in that app work.

        A new app or a last step with no effect lists it again; an item the request names stays listed.
        """
        app = str((snapshot.app or {}).get("bundle_id") or "")
        is_going_well = app == self.app and _last_word(history) in CHANGES
        self.app, self.turns = app, self.turns + 1 if is_going_well else 1
        if self.turns <= TURNS_WITH_MENUS:
            return snapshot

        named = named_menu(snapshot, self.request)
        return replace(snapshot, elements=[element for element in snapshot.elements
                                           if element.kind != "menu" or element.id in named])


def _last_word(history: list[str]) -> str:
    return next((line for line in reversed(history) if not line.startswith(LOOKS_ONLY)), "")


def told(history: list[str]) -> list[str]:
    """What ran, with the word that the screen changed only after the last step: the screen itself shows the rest.

    A wait right after a step that worked is not told as fruitless, unless the task waits for somebody else.
    """
    awaits_others = any(line.startswith(LONG_TASK) for line in history)
    lines: list[str] = []
    for step in _steps(history):
        changed = any(line in CHANGES for line in step)
        is_answered = changed and not awaits_others
        lines += ["wait" if is_answered and line == WAITED_ONCE else line
                  for line in step if not changed or line not in OVERTAKEN]

    return lines + history[-1:] if history and history[-1] in CHANGES else lines


def _steps(history: list[str]) -> list[list[str]]:
    """The history cut at each action, with the remarks that came after it."""
    steps: list[list[str]] = []
    for line in history:
        if steps and (line in OVERTAKEN or line.startswith(LOOKS_ONLY)):
            steps[-1].append(line)
        else:
            steps.append([line])

    return steps
