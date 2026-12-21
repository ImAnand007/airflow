from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..binding import Binding
from ..snapshot import Element, Snapshot
from .classify import structural_order
from .enums import RevisionKind
from .schema import WindowKey, normalize_window, window_key


@dataclass(frozen=True, slots=True)
class SnapshotStructure:
    pid: int
    window: str | None
    dialog: str
    focus: bytes
    geometry: tuple[tuple[float, float, float, float] | None, ...]
    selection: bytes
    content: bytes
    window_key: WindowKey | None = None

    def changed_kinds(self, previous: SnapshotStructure) -> tuple[RevisionKind, ...]:
        """Return the structural kinds that differ from a previous observation."""
        changed: set[RevisionKind] = set()
        if self.window != previous.window or self.window_key != previous.window_key:
            changed.add(RevisionKind.WINDOW)
        if self.dialog != previous.dialog:
            changed.add(RevisionKind.DIALOG)
        if self.focus != previous.focus:
            changed.add(RevisionKind.FOCUS)
        if self.geometry != previous.geometry:
            changed.add(RevisionKind.GEOMETRY)
        if self.selection != previous.selection or self.content != previous.content:
            changed.add(RevisionKind.CONTENT)

        return structural_order(changed)


def structure_of(snapshot: Snapshot) -> SnapshotStructure | None:
    """Extract structural metadata from a snapshot without pixels or user payload."""
    if not isinstance(snapshot, Snapshot):
        return None

    pid = _pid_of(snapshot)
    if pid is None:
        return None

    elements = [element for element in snapshot.elements if isinstance(element, Element) and element.kind != "menu"]
    return SnapshotStructure(
        pid=pid,
        window=normalize_window(snapshot.window),
        dialog=_dialog_of(snapshot),
        focus=_focus_of(elements),
        geometry=_geometry_of(elements),
        selection=_selection_of(elements),
        content=_content_of(snapshot, elements),
        window_key=window_key_for(snapshot),
    )


def window_key_for(snapshot: Snapshot) -> WindowKey | None:
    """Return the exact window identity carried by a snapshot, falling back to its title."""
    binding = snapshot.binding
    exact = binding.window if isinstance(binding, Binding) else None
    return window_key(snapshot.window, exact)


def _pid_of(snapshot: Snapshot) -> int | None:
    app = snapshot.app if isinstance(snapshot.app, dict) else {}
    pid = app.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    return pid


def _dialog_of(snapshot: Snapshot) -> str:
    if isinstance(snapshot.dialog, str) and snapshot.dialog:
        return snapshot.dialog
    return "sheet" if snapshot.scope == "sheet" else ""


def _focus_of(elements: Sequence[Element]) -> bytes:
    rows = tuple(
        (index, _text(element.kind), _text(element.label))
        for index, element in enumerate(elements)
        if element.focused
    )
    return _digest(rows)


def _selection_of(elements: Sequence[Element]) -> bytes:
    rows = tuple(
        (index, _text(element.kind), _text(element.label))
        for index, element in enumerate(elements)
        if element.selected
    )
    return _digest(rows)


def _geometry_of(elements: Sequence[Element]) -> tuple[tuple[float, float, float, float] | None, ...]:
    return tuple(_frame_tuple(element.frame) for element in elements)


def _frame_tuple(frame: object) -> tuple[float, float, float, float] | None:
    if not isinstance(frame, (list, tuple)) or len(frame) != 4:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in frame):
        return None
    if not all(math.isfinite(float(value)) for value in frame):
        return None
    return tuple(float(value) for value in frame)


def _content_of(snapshot: Snapshot, elements: Sequence[Element]) -> bytes:
    texts = tuple(_text(text) for text in snapshot.texts) if isinstance(snapshot.texts, (list, tuple)) else ()
    rows = tuple(
        (
            _text(element.kind),
            _text(element.label),
            _text(element.role),
            _text(element.value),
            bool(element.enabled),
            bool(element.selected),
            bool(element.in_web),
            bool(element.secure),
        )
        for element in elements
    )
    return _digest((texts, rows))


def _digest(value: object) -> bytes:
    return hashlib.blake2b(repr(value).encode("utf-8"), digest_size=16).digest()


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""
