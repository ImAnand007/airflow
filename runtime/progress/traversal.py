from __future__ import annotations

from ..binding import Binding
from ..draftprivacy import is_private_snapshot
from ..rows import list_rows
from ..snapshot import Snapshot
from .goals import Goal, direct_scroll_goal


class Traversal:
    def __init__(self, goal: Goal) -> None:
        self.goal = goal
        self._origin: tuple[int, Binding] | None = None

    def accepts(self, snapshot: Snapshot) -> bool:
        """Require the original public window and document before evaluating the visible destination."""
        if snapshot.scope or snapshot.context_menu or snapshot.dialog or is_private_snapshot(snapshot):
            return False

        pid = (snapshot.app or {}).get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False

        binding = snapshot.binding
        if binding is None or binding.window is None or (not self.goal.document_scroll and not list_rows(snapshot)):
            return False

        if self._origin is None:
            self._origin = pid, binding

        return self._origin == (pid, binding)


def affirmative_condition(transcript: str, code: str) -> bool:
    """Allow a grammatical negative only in the fixed part of a local scroll condition."""
    return direct_scroll_goal(transcript, code) is not None
