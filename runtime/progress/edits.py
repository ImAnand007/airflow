from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from ..actions import Action
from ..ax_labels import plain
from ..axtree import VALUE_LIMIT
from ..controlaction import typing_refusal
from ..mathrule import DECIMAL
from ..snapshot import Element, Snapshot
from ..widget import is_numeric
from .controls import NUMBER_PATTERN

SINGLE_LINE_KINDS = frozenset({"textfield", "searchfield", "combobox"})
TOGGLES = frozenset({"checkbox", "switch"})
SELECTIONS = frozenset({"radio", "tab"})
ARROWS = frozenset({"up", "down", "left", "right"})
PLACEHOLDER = "{"


@dataclass(frozen=True)
class ControlEdit:
    handle: object
    pid: int
    expected: bytes | bool
    kind: str
    redrawn_as: str = ""             # its name, for a control of a page, which may draw it anew when it changes
    page: object | None = None

    def found_in(self, snapshot: Snapshot) -> Element | None:
        """The same control in a later read, or the only one of its page with its name and kind once it was drawn anew."""
        same = _same_control(snapshot, self.handle, self.pid)
        is_on_its_page = _pid(snapshot) == self.pid and _page(snapshot) == self.page
        if same is not None or not self.redrawn_as or not is_on_its_page:
            return same

        alike = [element for element in snapshot.elements if element.in_web and not element.seen
                 and (element.kind, element.label) == (self.kind, self.redrawn_as)]

        return alike[0] if len(alike) == 1 else None

    def appears(self, snapshot: Snapshot) -> bool:
        """Whether the same visible control has the expected state or text."""
        element = self.found_in(snapshot)
        if element is None or element.secure or element.offscreen or element.kind != self.kind:
            return False

        if isinstance(self.expected, bool):
            return element.selected == self.expected

        if is_numeric(self.kind):
            observed = _number(element.value)
            return observed is not None and observed != self.expected

        return _digest(element.value) == self.expected


def build(action: Action, snapshot: Snapshot) -> ControlEdit | None:
    """Require a visible readback for a direct edit or state change on a native control."""
    element = _target(action, snapshot)
    if not element or element.handle is None or element.secure or element.offscreen or element.seen:
        return None

    pid = _pid(snapshot)
    if pid is None or not element.enabled:
        return None

    expected = _expectation(action, element)
    if expected is None:
        return None

    return ControlEdit(element.handle, pid, expected, element.kind, _name_in_its_page(element, snapshot), _page(snapshot))


def shown(pending: list[ControlEdit], snapshot: Snapshot) -> list[ControlEdit]:
    """The edits whose control is still on the screen: a page or a menu that opened over it says nothing of them."""
    return [edit for edit in pending if edit.found_in(snapshot) is not None]


def _page(snapshot: Snapshot) -> object | None:
    return snapshot.binding.page if snapshot.binding is not None else None


def _name_in_its_page(element: Element, snapshot: Snapshot) -> str:
    """The name that tells a control of a page from every other one of its kind, "" when it does not."""
    alike = [other for other in snapshot.elements if (other.kind, other.label) == (element.kind, element.label)]

    return element.label if element.in_web and len(alike) == 1 else ""


def _target(action: Action, snapshot: Snapshot) -> Element | None:
    if action.verb == "key" and action.text in ARROWS:
        focused = [element for element in snapshot.elements if element.focused and not element.seen]
        return focused[0] if len(focused) == 1 else None

    if action.target is None:
        return None
    if action.verb == "drag" and action.target2 is None:
        return snapshot.get(action.target)
    if action.verb in {"type", "press"} and action.start is None:
        return snapshot.get(action.target)

    return None


def _number(value: str) -> bytes | None:
    compact = value.strip()
    if len(compact) > VALUE_LIMIT or not NUMBER_PATTERN.fullmatch(compact):
        return None

    return _digest(str(Decimal(compact).as_integer_ratio()))


def _expectation(action: Action, element: Element) -> bytes | bool | None:
    if action.verb in {"key", "drag"}:
        return _number(element.value) if is_numeric(element.kind) else None

    if action.verb == "press":
        if element.kind in TOGGLES:
            return not element.selected
        if element.kind in SELECTIONS and not element.selected:
            return True

        return None

    if element.kind not in SINGLE_LINE_KINDS or typing_refusal(element) is not None:
        return None

    text = action.text
    if not text or PLACEHOLDER in text or DECIMAL in text or len(text) >= VALUE_LIMIT:
        return None

    return _digest(text) if plain(text) else None


def _pid(snapshot: Snapshot) -> int | None:
    pid = (snapshot.app or {}).get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        return pid

    return None


def _same_control(snapshot: Snapshot, handle: object, pid: int) -> Element | None:
    if _pid(snapshot) != pid:
        return None

    matches = [element for element in snapshot.elements
               if element.handle is not None and not element.seen and element.handle == handle]

    return matches[0] if len(matches) == 1 else None


def _digest(text: str) -> bytes:
    normalized = unicodedata.normalize("NFC", plain(text))

    return hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).digest()
