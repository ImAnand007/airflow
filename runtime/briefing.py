from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .progress.messages import CHANGES
from .snapshot import Snapshot

if TYPE_CHECKING:
    from .progress.tracker import Progress

TURNS_WITH_MENUS = 2          # in a row in one app; the menu bar is often the longest part of a turn


@dataclass
class Briefing:
    app: str = ""
    turns: int = 0

    def screen(self, snapshot: Snapshot, progress: Progress | None) -> Snapshot:
        """The screen a planner is told, without the menu bar once it was listed and the steps in that app work.

        A new app, a step with no effect or a fresh look lists it again.
        """
        app = str((snapshot.app or {}).get("bundle_id") or "")
        is_going_well = app == self.app and progress is not None and progress.has_new_effect
        self.app, self.turns = app, self.turns + 1 if is_going_well else 1
        if self.turns <= TURNS_WITH_MENUS:
            return snapshot

        return replace(snapshot, elements=[element for element in snapshot.elements if element.kind != "menu"])


def told(history: list[str]) -> list[str]:
    """What ran, with the word that the screen changed only after the last step: the screen itself shows the rest."""
    return [line for place, line in enumerate(history, 1) if line not in CHANGES or place == len(history)]
