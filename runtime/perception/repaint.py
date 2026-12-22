from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import linebreaks, strictness
from ..actions import Action
from ..binding import is_same_title
from ..picturebudget import PictureContext, take_context
from ..risklabels import writes_a_document
from ..snapshot import Element, Snapshot
from .meaning import located
from .schema import Region

if TYPE_CHECKING:
    from .watch import Watch

CLICKS = frozenset({"press", "open", "menu"})
AFTER_A_CLICK = frozenset({"press", "menu"})
LINE_KINDS = frozenset({"textfield", "combobox", "searchfield"})
KEYBOARD_VERBS = frozenset({"type", "paste", "key"})


@dataclass(frozen=True)
class Repaint:
    is_uncovered: Callable[[Element, Snapshot], bool] | None = None
    is_open_point: Callable[[Action, Snapshot, list[float] | None], bool] | None = None

    def keeps_point(self, last: Action | None, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        """Whether the click on a point that ran just before can be what redrew this one, still open to a click."""
        return follows_a_click(last, action) and self.is_open_to(action, snapshot, origin)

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


def follows_a_click(last: Action | None, action: Action) -> bool:
    """Whether a click of either button on a point comes right after a click on a point."""
    return are_clicks_on_points(last) and action.verb in AFTER_A_CLICK and action.start is not None


def is_insisted_on(refused: Action | None, action: Action) -> bool:
    """Whether the planner asks again for the click on a point it was just refused, now that it saw the screen again."""
    if refused is None or strictness.is_strict() or action.verb not in AFTER_A_CLICK or action.start is None:
        return False

    return (refused.verb, refused.start) == (action.verb, action.start)


def are_own_keys(last: Action | None, action: Action, snapshot: Snapshot) -> bool:
    """Whether a line sends keys where the line before it typed, a table or a field of a page: what is drawn there
    is its own text."""
    if last is None or strictness.is_strict():
        return False
    if not (linebreaks.is_in_a_table(None, snapshot) or _is_typed_in_a_page(last, action, snapshot)):
        return False

    return last.verb in KEYBOARD_VERBS and action.verb in KEYBOARD_VERBS and action.target is None


def _is_typed_in_a_page(last: Action, action: Action, snapshot: Snapshot) -> bool:
    """Whether Enter closes what was typed in a field of a page that holds it, or in a document, which redraws it."""
    field = next((element for element in snapshot.elements if element.focused), None)
    if field is None or not field.in_web or action.text != "enter":
        return False

    is_held = field.kind in LINE_KINDS and field.value.strip() == (last.text or "").strip()
    return is_held or writes_a_document(field, snapshot.elements)


def looks_the_same(watch: Watch, regions: tuple[Region, ...] | None) -> bool:
    """Whether the place is drawn as the planner saw it, which is enough whatever it is called."""
    return bool(regions) and not strictness.is_strict() and watch.is_current(regions)


def is_as_planned(last: Action | None, action: Action, watch: Watch, regions: tuple[Region, ...]) -> bool:
    """Whether the place of a line looks as it was planned, or was redrawn by the clicks of the same plan."""
    return watch.is_current(regions) or (not watch.is_lost() and follows_a_click(last, action))


def is_same_place(before: PictureContext, snapshot: Snapshot) -> bool:
    """Whether a read is of the app, the window, the page and the dialog that a turn was planned on."""
    current = take_context(snapshot)
    if current is None or snapshot.dialog != before.dialog:
        return False

    return (before.pid == current.pid and before.bundle_id == current.bundle_id
            and is_same_title(before, current) and before.binding == current.binding)


def came_to_nothing(last: Action | None, action: Action, watch: Watch) -> bool:
    """Whether the click before this one drew nothing in the whole window, so what was planned after it is off."""
    if are_clicks_on_points(last, action):
        return not watch.moves_soon()

    watch.take_moved()
    return False
