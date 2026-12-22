from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..actions import Action
from ..snapshot import Element, Snapshot
from .meaning import located

CLICKS = frozenset({"press", "open"})


@dataclass(frozen=True)
class Repaint:
    is_uncovered: Callable[[Element, Snapshot], bool] | None = None
    is_open_point: Callable[[Action, Snapshot, list[float] | None], bool] | None = None

    def keeps_point(self, last: Action | None, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        """Whether the click on a point that ran just before can be what redrew this one, still open to a click."""
        follows_a_click = last is not None and all(
            step.verb == "press" and step.start is not None for step in (last, action))

        return follows_a_click and self.is_open_to(action, snapshot, origin)

    def is_open_to(self, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        """Whether a click on a point has no risk and lands on what the planner was shown there."""
        return (action.verb in CLICKS and self.is_open_point is not None
                and self.is_open_point(action, snapshot, origin))

    def reached(self, action: Action, snapshot: Snapshot, fresh: Snapshot | None) -> Snapshot | None:
        """The newer read when the redrawn target is still what its place answers, else None."""
        if fresh is None or self.is_uncovered is None:
            return None
        target = fresh.get(located(action, snapshot, fresh).target)

        return fresh if target is not None and self.is_uncovered(target, fresh) else None
