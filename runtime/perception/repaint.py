from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..actions import Action
from ..snapshot import Element, Snapshot
from .meaning import located
from .schema import Region

if TYPE_CHECKING:
    from .watch import Watch

CLICKS = frozenset({"press", "open"})


@dataclass(frozen=True)
class Repaint:
    is_uncovered: Callable[[Element, Snapshot], bool] | None = None
    is_open_point: Callable[[Action, Snapshot, list[float] | None], bool] | None = None

    def keeps_point(self, last: Action | None, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        """Whether the click on a point that ran just before can be what redrew this one, still open to a click."""
        return are_clicks_on_points(last, action) and self.is_open_to(action, snapshot, origin)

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


def are_clicks_on_points(*steps: Action | None) -> bool:
    return all(step is not None and step.verb == "press" and step.start is not None for step in steps)


def is_as_planned(last: Action | None, action: Action, watch: Watch, regions: tuple[Region, ...]) -> bool:
    """Whether the place of a line looks as it was planned, or was redrawn by the clicks of the same plan."""
    return watch.is_current(regions) or (not watch.is_lost() and are_clicks_on_points(last, action))


def came_to_nothing(last: Action | None, action: Action, watch: Watch) -> bool:
    """Whether the click before this one drew nothing in the whole window, so what was planned after it is off."""
    if are_clicks_on_points(last, action):
        return not watch.moves_soon()

    watch.take_moved()
    return False
