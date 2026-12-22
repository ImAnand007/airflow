from __future__ import annotations

from dataclasses import dataclass

from ..actions import Action
from ..snapshot import Element, Snapshot
from .stagnation import EDITABLE_KINDS

FEWEST_DEPARTURES = 2
MOST_FORM_CONTROLS = 12          # more are a page that also has a field, such as its search
WRITING_VERBS = frozenset({"dictate", "paste", "type"})
LEFT_UNFILLED = (
    "This was already opened {count} times in this task and left every time with nothing done in it. If the request "
    "needs it, fill it in and press its button now; if not, do not open it again.")


@dataclass
class Form:
    departures: int = 0
    is_written: bool = False


class UnfilledForms:
    def __init__(self) -> None:
        self._forms: dict[int, Form] = {}
        self._here: Form | None = None
        self._place: int | None = None
        self._opened_from: int | None = None

    def observe(self, place: int, snapshot: Snapshot, *, has_moved_place: bool, is_idle: bool) -> None:
        """Count the form that a step left for the screen it was opened from, and note the one in front.

        Args:
            place: The words of the read, as a place of the task.
            snapshot: The read.
            has_moved_place: Whether a step brought up another place.
            is_idle: Whether that place shows what it showed before: a form that was sent or chosen in changes it.
        """
        if has_moved_place and self._here is not None:
            is_left_for_nothing = is_idle and place == self._opened_from
            self._here.departures = self._here.departures + 1 if is_left_for_nothing else 0
        if has_moved_place:
            self._opened_from = self._place

        self._place = place
        self._here = self._forms.setdefault(place, Form()) if _is_unfilled_form(snapshot) else None

    def add(self, action: Action) -> None:
        """Note that a step wrote in the form in front."""
        if self._here is not None and action.verb in WRITING_VERBS:
            self._here.is_written = True

    def notes(self) -> list[str]:
        """What the planner has to be told of a form it opens again and again and never fills in."""
        form = self._here
        if form is None or form.is_written or form.departures < FEWEST_DEPARTURES:
            return []

        return [LEFT_UNFILLED.format(count=form.departures)]


def _is_unfilled_form(snapshot: Snapshot) -> bool:
    is_page = any(element.in_web for element in snapshot.elements)
    controls = [element for element in snapshot.elements if _is_control(element) and (element.in_web or not is_page)]

    return len(controls) <= MOST_FORM_CONTROLS and any(map(_is_empty_field, controls))


def _is_control(element: Element) -> bool:
    return element.enabled and not element.seen and element.kind not in ("canvas", "menu")


def _is_empty_field(element: Element) -> bool:
    return element.kind in EDITABLE_KINDS and not element.secure and not element.value
