from __future__ import annotations

from dataclasses import dataclass, replace

from .longtask import WAITED
from .progress.messages import CHANGES, NO_EFFECT, UNKNOWN
from .snapshot import Snapshot

LOOKS_ONLY = ("look   ->", "wait   ->", "long   ->")
OVERTAKEN = CHANGES | {NO_EFFECT, UNKNOWN}      # what the change that arrived later makes out of date
WAITED_ONCE = WAITED.format(n=1)
TURNS_WITH_MENUS = 2          # in a row in one app; the menu bar is often the longest part of a turn


@dataclass
class Briefing:
    app: str = ""
    turns: int = 0

    def screen(self, snapshot: Snapshot, history: list[str]) -> Snapshot:
        """The screen a planner is told, without the menu bar once it was listed and the steps in that app work.

        A new app or a last step with no effect lists it again.
        """
        app = str((snapshot.app or {}).get("bundle_id") or "")
        is_going_well = app == self.app and _last_word(history) in CHANGES
        self.app, self.turns = app, self.turns + 1 if is_going_well else 1
        if self.turns <= TURNS_WITH_MENUS:
            return snapshot

        return replace(snapshot, elements=[element for element in snapshot.elements if element.kind != "menu"])


def _last_word(history: list[str]) -> str:
    return next((line for line in reversed(history) if not line.startswith(LOOKS_ONLY)), "")


def told(history: list[str]) -> list[str]:
    """What ran, with the word that the screen changed only after the last step: the screen itself shows the rest."""
    lines: list[str] = []
    for step in _steps(history):
        changed = any(line in CHANGES for line in step)
        lines += [line.partition("   ->")[0] if changed and line == WAITED_ONCE else line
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
