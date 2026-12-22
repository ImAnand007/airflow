from __future__ import annotations

from collections import Counter
from dataclasses import replace

from . import strictness
from .ground import is_frame
from .snapshot import Element, Snapshot


def carried[Read: Snapshot | None](planned: Read, fresh: Snapshot) -> Read:
    """An earlier read with its controls tied to the ones the app drew again in their place.

    A page may build a whole grid again on every click: each cell is new to the system and the same to the person.
    Only a control with a name of its own, in the same place, is known to be the same one.
    """
    if planned is None or strictness.is_strict():
        return planned
    live = {element.handle for element in fresh.elements if element.handle is not None}
    if all(element.handle is None or element.handle in live for element in planned.elements):
        return planned

    names = Counter(_name(element) for element in planned.elements), Counter(_name(element) for element in fresh.elements)

    return replace(planned, elements=[
        _tied(element, fresh, names) if element.handle is not None and element.handle not in live else element
        for element in planned.elements])


def tied_by_name(planned: Snapshot | None, fresh: Snapshot) -> Snapshot | None:
    """An earlier read with the controls that are no longer there tied to the ones of their kind and name, in any place.

    It is for the lines that a reply prepared long before: the page may have been drawn again around them. A control whose
    name, or the item it is in, does not tell it from the others stays as it was, and its line is then refused.
    """
    if planned is None or strictness.is_strict():
        return planned
    live = {element.handle for element in fresh.elements if element.handle is not None}
    counts = Counter(map(_name_in_its_item, planned.elements)), Counter(map(_name_in_its_item, fresh.elements))
    again = {_name_in_its_item(element): element for element in fresh.elements}

    def is_told_apart(element: Element) -> bool:
        return bool(element.label) and all(counted[_name_in_its_item(element)] == 1 for counted in counts)

    return replace(planned, elements=[
        replace(element, handle=again[_name_in_its_item(element)].handle)
        if element.handle is not None and element.handle not in live and is_told_apart(element) else element
        for element in planned.elements])


def _name_in_its_item(element: Element) -> tuple[object, ...]:
    return *_name(element), element.item


def _tied(element: Element, fresh: Snapshot, names: tuple[Counter, Counter]) -> Element:
    again = fresh.get(element.id)
    is_the_only_one = bool(element.label) and all(counted[_name(element)] == 1 for counted in names)
    if again is None or again.handle is None or not is_the_only_one or _name(again) != _name(element):
        return element

    is_in_place = is_frame(element.frame) and element.frame == again.frame
    return replace(element, handle=again.handle) if is_in_place else element


def _name(element: Element) -> tuple[object, ...]:
    return element.role, element.kind, element.label, element.href, element.secure
