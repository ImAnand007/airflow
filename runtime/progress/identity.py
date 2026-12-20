from __future__ import annotations

from ..actions import Action
from ..binding import Binding
from ..snapshot import Snapshot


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

    def handle(self, reference: object) -> tuple[bool, int]:
        """Keep equal native references together for this task, including unhashable handles."""
        try:
            return True, hash(reference)
        except TypeError:
            if reference not in self._handles:
                self._handles.append(reference)

            return False, self._handles.index(reference)

    def action(self, action: Action, snapshot: Snapshot | None) -> int:
        """Identify an attempted operation without storing its text or transient element IDs."""
        if snapshot is None or action.target is None:
            return hash(action.line())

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
            return "handle", self.handle(element.handle)

        if element.frame:
            return "frame", element.kind, tuple(element.frame)

        return "id", identifier
