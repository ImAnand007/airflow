from __future__ import annotations

from ..actions import Action
from ..axtree import TEXT_ROLES, Element
from ..surface import SURFACE_KIND
from .enums import Deed
from .limits import DELETE_KEY_COMBINATION, LIST_ITEM_KINDS, NAME_LIMIT_IN_CHARACTERS

EDITABLE_KINDS = ("textfield", "textarea", "searchfield", "combobox")


def _label(element: Element) -> str:
    return " ".join((element.label or "").split())


def _is_editable(element: Element) -> bool:
    return element.role in TEXT_ROLES or element.kind in EDITABLE_KINDS


def _is_list_item(element: Element) -> bool:
    return element.kind in LIST_ITEM_KINDS and not element.in_web


def _surface_lines(deed: Deed, element: Element, pointer: tuple[float, float] | None) -> tuple[str, ...] | None:
    """A drawing surface has no names in it: only a press or an open on the point the pointer was
    on, counted in whole points from its top-left corner. Anything else goes the usual way."""
    if deed not in (Deed.OPEN, Deed.PRESS) or pointer is None or not element.frame:
        return None

    left, top = float(element.frame[0]), float(element.frame[1])
    start = (round(pointer[0] - left), round(pointer[1] - top))
    verb = "open" if deed is Deed.OPEN else "press"
    return (Action(verb, target=element.id, start=start).line(),)


def lines_for(deed: Deed, element: Element, pointer: tuple[float, float] | None = None) -> tuple[str, ...] | None:
    """The action lines that do what the clause asks to the element it points at, the same lines
    a rule or the selector writes when the element is named. `pointer` is where the pointer stayed
    on it, which a drawing surface needs. None when the element cannot take it (pasting into
    something that is not a field, deleting what is not an item of a list), and the sentence then
    goes the usual way."""
    if element.kind == SURFACE_KIND:
        return _surface_lines(deed, element, pointer)

    target = element.id
    if deed is Deed.OPEN:
        return (Action("open", target=target).line(),)
    if deed is Deed.PRESS:
        return (Action("press", target=target).line(),)
    if deed is Deed.COPY:
        return (Action("copy", target=target).line(),) if _label(element) else None
    if deed is Deed.PASTE:
        return (Action("paste", target=target).line(),) if _is_editable(element) else None
    if deed is Deed.DELETE:
        if not _is_list_item(element):
            return None
        return Action("press", target=target).line(), Action("key", text=DELETE_KEY_COMBINATION).line()
    label = _label(element)[:NAME_LIMIT_IN_CHARACTERS]
    return (Action("note", target=target, text=label).line(),) if label else None
