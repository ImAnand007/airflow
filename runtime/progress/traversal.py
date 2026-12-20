from __future__ import annotations

from ..binding import Binding
from ..draftprivacy import is_private_snapshot
from ..rows import list_rows
from ..snapshot import Snapshot
from .goals import Goal


class Traversal:
    def __init__(self, goal: Goal) -> None:
        self.goal = goal
        self._origin: tuple[int, Binding] | None = None

    def accepts(self, snapshot: Snapshot) -> bool:
        """Require visible rows in the same public window and document on every read."""
        if snapshot.scope or snapshot.context_menu or snapshot.dialog or is_private_snapshot(snapshot):
            return False

        pid = (snapshot.app or {}).get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False

        binding = snapshot.binding
        if binding is None or binding.window is None or not list_rows(snapshot):
            return False

        if self._origin is None:
            self._origin = pid, binding

        return self._origin == (pid, binding)
