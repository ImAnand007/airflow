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

    def appears(self, snapshot: Snapshot) -> bool:
        """Whether the same visible control has the expected state or text."""
        element = _same_control(snapshot, self.handle, self.pid)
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

    return ControlEdit(element.handle, pid, expected, element.kind)


def shown(pending: list[ControlEdit], snapshot: Snapshot) -> list[ControlEdit]:
    """The edits whose control is still on the screen: a page or a menu that opened over it says nothing of them."""
    return [edit for edit in pending if _same_control(snapshot, edit.handle, edit.pid) is not None]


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
