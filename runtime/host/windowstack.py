from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Protocol

STATUS_ITEM_LAYER = 25     # the icons of the menu bar, and above them the open menus
LEAST_SIZE = (80, 60)
SHEET_ROLE = "AXSheet"
MOST_CHILDREN_ASKED = 60
MOST_NESTED_SHEETS = 8

type Window = tuple[int, list[float]]


class Accessibility(Protocol):
    def AXUIElementCopyAttributeValue(self, element: object, name: str, out: None) -> tuple[int, object]: ...


def windows_of(infos: Iterable[Mapping[str, object]], pid: int) -> tuple[list[Window], list[Window]]:
    """The normal windows of a process and the ones that float over the others, each front to back."""
    normal: list[Window] = []
    floating: list[Window] = []
    for info in infos:
        layer = info.get("kCGWindowLayer") or 0
        if info.get("kCGWindowOwnerPID") != pid or not 0 <= layer < STATUS_ITEM_LAYER:
            continue
        bounds = info.get("kCGWindowBounds") or {}
        frame = [float(bounds.get(side, 0)) for side in ("X", "Y", "Width", "Height")]
        if frame[2] >= LEAST_SIZE[0] and frame[3] >= LEAST_SIZE[1]:
            (floating if layer else normal).append((int(info.get("kCGWindowNumber")), frame))

    return normal, floating


def floating_with_the_focus(floating: Iterable[Window], focused: list[float] | None) -> Window | None:
    """The floating window that is the focused one, within a point of rounding: an offer or a panel over the rest."""
    if focused is None:
        return None

    return next((window for window in floating
                 if all(abs(one - other) <= 1.0 for one, other in zip(window[1], focused, strict=True))), None)


def sheet_of(accessibility: Accessibility, window: object) -> object | None:
    """The sheet being worked in over a window: the innermost one, when a sheet opened another over itself."""
    innermost = None
    for _ in range(MOST_NESTED_SHEETS):
        sheet = _sheet_among_children(accessibility, innermost or window)
        if sheet is None:
            break
        innermost = sheet

    return innermost


def _sheet_among_children(accessibility: Accessibility, parent: object) -> object | None:
    err, children = accessibility.AXUIElementCopyAttributeValue(parent, "AXChildren", None)
    for child in list(children or ())[:MOST_CHILDREN_ASKED] if err == 0 else ():
        if accessibility.AXUIElementCopyAttributeValue(child, "AXRole", None)[1] == SHEET_ROLE:
            return child

    return None
