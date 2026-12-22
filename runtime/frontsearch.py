from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from . import cellbox
from .browserread import is_browser_bundle
from .fast import BRAIN, Step
from .snapshot import Element, Snapshot

SEARCH_KIND = "searchfield"
SEARCH_ROLE = "AXSearchField"
SEARCH_REGION = "search"
TEXT_KIND = "textfield"


class Command(Protocol):
    pre_snap: Snapshot | None

    def _screen(self) -> Snapshot: ...


def is_wanted(live: Command, steps: Sequence[Step]) -> bool:
    """Whether what names no place is asked where the app in front has one: its own search, or a sheet for a note.

    Only the planner can tell a place from the weather, so it then chooses between that app and the usual place.

    Args:
        live: The running command, with the window read when speech began. A window that was not read
            then is read now, because a results page opened over it cannot be taken back.
        steps: What the rules made of the request.
    """
    if not any(step.is_unplaced for step in steps):
        return False
    front = live.pre_snap or live._screen()

    return any(step.is_unplaced and _has_a_place(front, step) for step in steps)


def leave_open(live: Command, steps: list[Step]) -> list[Step]:
    """The steps with everything that names no place left to the planner, when it is the one to choose."""
    if not is_wanted(live, steps):
        return steps

    return [replace(step, status=BRAIN, line=None, recipe=()) if step.is_unplaced else step for step in steps]


def _has_a_place(front: Snapshot, step: Step) -> bool:
    return cellbox.is_a_sheet(front) if step.recipe else has_own_search(front)


def has_own_search(snapshot: Snapshot) -> bool:
    """Whether the window in front belongs to an app, not to a browser, and shows a search field."""
    if is_browser_bundle((snapshot.app or {}).get("bundle_id")):
        return False

    return any(_is_search_field(element) for element in snapshot.elements)


def _is_search_field(element: Element) -> bool:
    if not element.enabled or element.offscreen or element.secure:
        return False
    if element.kind == SEARCH_KIND or SEARCH_ROLE in (element.role, element.subrole):
        return True

    return element.kind == TEXT_KIND and element.region == SEARCH_REGION
