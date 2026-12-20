from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass

from ..actions import Action
from ..ax_labels import plain
from ..axtree import VALUE_LIMIT
from ..controlaction import typing_refusal
from ..mathrule import DECIMAL
from ..snapshot import Element, Snapshot

SINGLE_LINE_KINDS = frozenset({"textfield", "searchfield", "combobox"})
PLACEHOLDER = "{"


@dataclass(frozen=True)
class FieldEdit:
    handle: object
    pid: int
    expected: bytes
    kind: str

    def appears(self, snapshot: Snapshot) -> bool:
        """Whether the same field holds the requested text on this screen."""
        element = _same_field(snapshot, self.handle, self.pid)
        if element is None or element.secure or element.offscreen or element.kind != self.kind:
            return False

        return _digest(element.value) == self.expected


def build(action: Action, snapshot: Snapshot) -> FieldEdit | None:
    """The proof a direct type into one readable single-line field needs, or None."""
    if action.verb != "type" or action.target is None or not action.text:
        return None
    if PLACEHOLDER in action.text or DECIMAL in action.text or len(action.text) >= VALUE_LIMIT:
        return None

    element = snapshot.get(action.target)
    if element is None or not _is_proof_field(element):
        return None

    pid = _pid(snapshot)
    if not plain(action.text) or pid is None:
        return None

    return FieldEdit(handle=element.handle, pid=pid, expected=_digest(action.text), kind=element.kind)


def _is_proof_field(element: Element) -> bool:
    if element.kind not in SINGLE_LINE_KINDS or element.handle is None:
        return False
    if element.secure or element.offscreen or element.seen:
        return False

    return typing_refusal(element) is None


def _pid(snapshot: Snapshot) -> int | None:
    pid = (snapshot.app or {}).get("pid")
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        return pid

    return None


def _same_field(snapshot: Snapshot, handle: object, pid: int) -> Element | None:
    if _pid(snapshot) != pid:
        return None

    matches = [element for element in snapshot.elements
               if element.handle is not None and not element.seen and element.handle == handle]

    return matches[0] if len(matches) == 1 else None


def _digest(text: str) -> bytes:
    normalized = unicodedata.normalize("NFC", plain(text))

    return hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).digest()
