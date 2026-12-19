from __future__ import annotations

from collections.abc import Iterator, Sequence

from . import copyguard, ground, pastecontrols
from .snapshot import Element, Snapshot

REFUSAL = "an explicit clipboard control is activated through its accessible element, not at a point"
POINT_VERBS = frozenset({"press", "open"})
_EVIDENCE_SEPARATOR = " | "


def has_clipboard_control(snapshot: Snapshot, target: Element,
                          evidence: Sequence[tuple[ground.Point, str]]) -> bool:
    """Whether the judged point or its target names an explicit Copy, Cut or Paste control."""
    if any(_is_clipboard_name(label) for _point, label in evidence):
        return True
    if _is_clipboard_element(target):
        return True

    return any(_is_clipboard_element(element)
               for point, _label in evidence
               for element in _elements_at(snapshot, point))


def _is_clipboard_name(label: str) -> bool:
    for piece in label.split(_EVIDENCE_SEPARATOR):
        command = piece.strip()
        if not command:
            continue
        if copyguard.is_clipboard_label(command) or pastecontrols.is_paste_label(command):
            return True
        if copyguard.is_clipboard_shortcut(command) or pastecontrols.is_paste_shortcut(command):
            return True

    return False


def _is_clipboard_element(element: Element) -> bool:
    return copyguard.is_clipboard_element(element) or pastecontrols.is_paste_element(element)


def _elements_at(snapshot: Snapshot, point: ground.Point) -> Iterator[Element]:
    for element in snapshot.elements:
        if element.offscreen or not ground.is_frame(element.frame):
            continue
        if ground.inside(element.frame, point):
            yield element
