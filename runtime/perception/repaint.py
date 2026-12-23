from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .. import linebreaks, strictness
from ..actions import Action
from ..binding import is_same_title
from ..controlaction import TEXT_INPUT_KINDS
from ..ownstep import POINT_VERBS, are_clicks_on_points, can_redraw_place
from ..picturebudget import PictureContext, take_context
from ..revision import located
from ..risklabels import writes_a_document
from ..snapshot import Element, Snapshot
from .meaning import READ_ERRORS
from .schema import Region

if TYPE_CHECKING:
    from .inplace import PlaceCheck
    from .watch import Watch

CLICKS = frozenset({"press", "open", "menu"})
CLOSING_KEYS = frozenset({"enter", "tab"})
KEYBOARD_VERBS = frozenset({"type", "paste", "key"})


@dataclass(frozen=True)
class PlannedPoint:
    action: Action
    snapshot: Snapshot
    origin: list[float] | None
    context: PictureContext | None


@dataclass(frozen=True)
class Repaint:
    is_uncovered: Callable[[Element, Snapshot], bool] | None = None
    is_open_point: Callable[[Action, Snapshot, list[float] | None], bool] | None = None
    has_come: Callable[[], bool] | None = None      # whether the line waited for its place to change, and it did
    is_in_place: PlaceCheck | None = None           # whether what a line acts on is right now as a read has it

    def is_open_to(self, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        """Whether a line on a point has no risk and lands on what the planner was shown there."""
        verbs = CLICKS if strictness.is_strict() else POINT_VERBS
        return (action.verb in verbs and self.is_open_point is not None
                and self.is_open_point(action, snapshot, origin))

    def reached(self, action: Action, snapshot: Snapshot, fresh: Snapshot | None) -> Snapshot | None:
        """The newer read when the redrawn target is still what its place answers, else None."""
        if fresh is None or self.is_uncovered is None:
            return None
        target = fresh.get(located(action, snapshot, fresh).target)

        return fresh if target is not None and self.is_uncovered(target, fresh) else None

    def on_what_came(self, planned: PlannedPoint, read: Callable[[], Snapshot]) -> Snapshot | None:
        """A newer read for a line on a point that waited for a change, None when it may not run there.

        What came is not what the planner saw, so it may neither have a risk nor be covered.
        """
        if strictness.is_strict() or planned.context is None or self.has_come is None or not self.has_come():
            return None
        try:
            fresh = read()
        except READ_ERRORS:
            return None
        if not is_same_place(planned.context, fresh):
            return None

        _bring_surface(planned, fresh)
        action = located(planned.action, planned.snapshot, fresh)

        return fresh if self.is_open_to(action, fresh, planned.origin) else None


def _bring_surface(planned: PlannedPoint, fresh: Snapshot) -> None:
    """Add the surface that only a picture showed to a read of the tree, which never lists it."""
    surface = planned.snapshot.get(planned.action.target)
    if surface is not None and surface.handle is None:
        fresh.add([replace(surface, id=max((element.id for element in fresh.elements), default=0) + 1)])


def is_insisted_on(refused: Action | None, action: Action) -> bool:
    """Whether the planner asks again for the line on a point it was just refused, now that it saw the screen again."""
    if refused is None or strictness.is_strict():
        return False

    return (refused.verb, refused.start, refused.end) == (action.verb, action.start, action.end)


def are_own_keys(last: Action | None, action: Action, snapshot: Snapshot) -> bool:
    """Whether a line sends keys where the line before it typed, a table or a field of a page: what is drawn there
    is its own text."""
    if last is None or strictness.is_strict():
        return False
    if not (linebreaks.is_in_a_table(None, snapshot) or _is_typed_in_a_page(last, action, snapshot)):
        return False

    return last.verb in KEYBOARD_VERBS and action.verb in KEYBOARD_VERBS and action.target is None


def _is_typed_in_a_page(last: Action, action: Action, snapshot: Snapshot) -> bool:
    """Whether Enter or Tab closes what was typed in a field of a page that holds it, or in a document."""
    field = next((element for element in snapshot.elements if element.focused), None)
    if field is None or not field.in_web or action.text not in CLOSING_KEYS:
        return False

    is_held = field.kind in TEXT_INPUT_KINDS and field.value.strip() == (last.text or "").strip()
    return is_held or writes_a_document(field, snapshot.elements)


def looks_the_same(watch: Watch, regions: tuple[Region, ...] | None) -> bool:
    """Whether the place is drawn as the planner saw it, which is enough whatever it is called."""
    return bool(regions) and not strictness.is_strict() and watch.is_current(regions)


def is_as_planned(last: Action | None, action: Action, watch: Watch, regions: tuple[Region, ...]) -> bool:
    """Whether the place of a line looks as it was planned, or was redrawn by the steps of the same plan."""
    return watch.is_current(regions) or (not watch.is_lost() and can_redraw_place(last, action))


def is_same_place(before: PictureContext, snapshot: Snapshot) -> bool:
    """Whether a read is of the app, the window, the page and the dialog that a turn was planned on."""
    current = take_context(snapshot)
    if current is None or current.dialog != before.dialog:
        return False

    return (before.pid == current.pid and before.bundle_id == current.bundle_id
            and is_same_title(before, current) and before.binding == current.binding)


def came_to_nothing(last: Action | None, action: Action, watch: Watch) -> bool:
    """Whether the click before this one drew nothing in the whole window, so what was planned after it is off."""
    if are_clicks_on_points(last, action):
        return not watch.moves_soon()

    watch.take_moved()
    return False
