from __future__ import annotations

from dataclasses import replace

from ..actions import Action
from ..binding import Binding
from ..snapshot import Element, Snapshot
from .screen import visibly_different


def readback_origin(snapshot: Snapshot | None) -> tuple[int, Binding] | None:
    """Bind a delayed read to one app, window and document outside transient overlays."""
    if snapshot is None or snapshot.scope or snapshot.dialog or snapshot.context_menu:
        return None

    pid = (snapshot.app or {}).get("pid")
    binding = snapshot.binding
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or not binding or binding.window is None:
        return None

    return pid, binding


class Identities:
    def __init__(self) -> None:
        self._handles: list[object] = []
        self._pictures: list[bytes] = []
        self._controls: dict[tuple, tuple[bool, int]] = {}

    def handle(self, reference: object) -> tuple[bool, int]:
        """Keep equal native references together for this task, including unhashable handles."""
        try:
            return True, hash(reference)
        except TypeError:
            if reference not in self._handles:
                self._handles.append(reference)

            return False, self._handles.index(reference)

    def picture(self, pixels: bytes | None) -> int | None:
        """The place of the first picture this one looks the same as, so that a caret or a shade is not a new state."""
        if pixels is None:
            return None

        same = next((place for place, seen in enumerate(self._pictures) if not visibly_different(seen, pixels)), None)
        if same is None:
            self._pictures.append(pixels)

        return len(self._pictures) - 1 if same is None else same

    def action(self, action: Action, snapshot: Snapshot | None) -> int:
        """Identify an attempted operation without storing its text or transient element IDs."""
        if snapshot is None or action.target is None:
            return hash(replace(action, times=1).line())

        return hash((
            action.verb, self._target(snapshot, action.target), self._target(snapshot, action.target2),
            action.text, action.shape, action.dx, action.dy, action.start, action.end,
        ))

    def _target(self, snapshot: Snapshot, identifier: int | None) -> tuple | None:
        if identifier is None:
            return None

        element = snapshot.get(identifier)
        if element is None:
            return "id", identifier

        if element.handle is not None:
            return "handle", self._control(element)

        if element.frame:
            return "frame", element.kind, tuple(element.frame)

        return "id", identifier

    def _control(self, element: Element) -> tuple[bool, int]:
        """The first reference seen of a control: a panel that opens again is built anew, with new references."""
        reference = self.handle(element.handle)
        if not element.frame:
            return reference

        return self._controls.setdefault((element.kind, element.label, tuple(element.frame)), reference)
