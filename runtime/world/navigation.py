from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from .. import safety
from ..actions import Action
from ..browserread import is_browser_bundle
from ..grounding import words
from ..snapshot import Element, Snapshot
from ..surface import SURFACE_KIND
from . import controls
from .privacy import FILE_NAME

SIDEBAR = "sidebar"
LISTED_KINDS = frozenset(("row", "cell"))
DOCUMENT_KINDS = frozenset(("textarea", SURFACE_KIND))      # what a window shows a document in
TAB_BUTTON = "AXTabButton"          # the subrole that tells a tab of a tab group from an ordinary radio button


@dataclass(frozen=True)
class Level:
    closed: tuple[Action, ...]               # the lines that open the places that are not showing
    opened: tuple[Action, ...]               # the lines that open again the ones that are
    known: frozenset[str]                    # every place on the screen, as `controls.describe` names it


def level_of(snapshot: Snapshot, known: Collection[str] = ()) -> Level:
    """The rows of a sidebar and the tabs that can be visited and left again, without the places already known."""
    rows = [element for element in snapshot.elements if element.kind == "row" and element.region == SIDEBAR]
    tabs = [element for element in snapshot.elements if _is_tab(element)]
    groups = [[place for place in group if controls.describe(place) not in known] for group in (rows, tabs)]
    offered = [place for group in groups if _can_be_left(group, snapshot) for place in group]
    closed = [place for place in offered if not place.selected and controls.COLUMN_SEPARATOR not in place.label]

    return Level(_lines(closed, snapshot), _lines(_open(offered), snapshot),
                 frozenset(map(controls.describe, (*rows, *tabs))))


def press(place: Element) -> Action:
    """The line that opens a place of the screen it was read on."""
    return Action("press", target=place.id)


def _is_tab(element: Element) -> bool:
    is_tab = element.kind == "tab" or element.kind == "radio" and element.subrole == TAB_BUTTON

    return is_tab and not element.offscreen


def _lines(places: Iterable[Element], snapshot: Snapshot) -> tuple[Action, ...]:
    """The lines that find these places again, without those that carry a risk or cannot be told apart."""
    lines = [controls.named(press(place), snapshot) for place in places
             if safety.classify(press(place), snapshot, place) is None]

    return tuple(line for line in lines if line is not None)


def _open(places: Iterable[Element]) -> list[Element]:
    return [place for place in places if place.selected]


def _can_be_left(places: list[Element], snapshot: Snapshot) -> bool:
    """Whether the place that is showing can be opened again, and these are places of the app."""
    opened = _open(places)
    if not opened or len(_lines(opened, snapshot)) < len(opened) or _hold_documents(places, snapshot):
        return False

    return places[0].kind != "row" or len(opened) == 1 and _are_sections(snapshot)


def _are_sections(snapshot: Snapshot) -> bool:
    """Whether a sidebar divides an app: next to a list or to something to write in, its rows hold what is the user's,
    and opening one could mark a message as read."""
    return not any(element.kind in DOCUMENT_KINDS or element.kind in LISTED_KINDS and element.region != SIDEBAR
                   for element in snapshot.elements)


def _hold_documents(places: list[Element], snapshot: Snapshot) -> bool:
    """Whether these places are the user's pages or files and not places of the app.

    A window named after its open tab proves nothing by itself, settings do that too: it also has to show
    something to write or draw in.
    """
    if is_browser_bundle((snapshot.app or {}).get("bundle_id")) or any(FILE_NAME.search(one.label) for one in places):
        return True
    if snapshot.binding is not None and snapshot.binding.url and not all(place.in_web for place in places):
        return True                          # tabs around a page are pages; the tabs of a page are its own

    # One word in common is enough: a tab may cut its title or add its state to it.
    title = set(words(snapshot.window).split())
    is_named_after = any(title & set(words(place.label).split()) for place in _open(places))

    return is_named_after and any(element.kind in DOCUMENT_KINDS for element in snapshot.elements)
