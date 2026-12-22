from __future__ import annotations

from ..ground import is_frame
from ..placed import WINDOW_ROLE
from ..snapshot import Element
from .limits import MOST_UNNAMED, UNNAMED_SIDES

PRESSED_ROLES = frozenset({"AXButton", "AXLink", "AXCheckBox", "AXRadioButton", "AXSwitch", "AXToggle",
                           "AXMenuButton", "AXPopUpButton"})
PLAIN_SUBROLES = frozenset({"", "AXSwitch", "AXToggle"})       # any other is a part of a window or of a scroll bar


class Unnamed:
    def __init__(self, window: dict) -> None:
        """List the first controls of a page that say no name, each by its place.

        Args:
            window: The tree of the window they are read in.
        """
        self._frame = window.get("frame") if window.get("role") == WINDOW_ROLE else None
        self._taken = 0

    def takes(self, node: dict) -> bool:
        """Whether a control with no name is listed: in view, at the size of a control, and not one too many."""
        if self._taken >= MOST_UNNAMED or not _is_plain(node) or not self._holds(node.get("frame")):
            return False

        self._taken += 1
        return True

    def place(self, element: Element) -> None:
        """Say where a control without a name is, by the rulers of the window's picture."""
        if not element.label and not element.value and element.role in PRESSED_ROLES:
            element.place = self._middle(element.frame)

    def _holds(self, frame: list[float] | None) -> bool:
        if not is_frame(frame) or not is_frame(self._frame):
            return False

        smallest, largest = UNNAMED_SIDES
        x, y = self._middle(frame)

        return all(smallest <= side <= largest for side in frame[2:]) and 0 <= x < self._frame[2] and 0 <= y < self._frame[3]

    def _middle(self, frame: list[float]) -> tuple[int, int]:
        return tuple(round(frame[axis] + frame[axis + 2] / 2 - self._frame[axis]) for axis in (0, 1))


def _is_plain(node: dict) -> bool:
    if not node.get("in_web") or node.get("offscreen"):
        return False

    return node.get("role") in PRESSED_ROLES and node.get("subrole", "") in PLAIN_SUBROLES
