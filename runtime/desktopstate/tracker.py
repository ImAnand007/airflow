from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable

from .enums import RevisionKind
from .schema import (
    DesktopRevisions,
    ObservedNotification,
    RevisionSnapshot,
    StructuralDelta,
    StructuralRevision,
)
from .store import DesktopState


class RevisionTracker:
    def __init__(
        self,
        pid: int,
        state: DesktopState | None = None,
        clock: Callable[[], float] = time.monotonic,
        maximum_marks: int = 32,
    ) -> None:
        self.pid = pid
        self.state = state if state is not None else DesktopState()
        self.clock = clock
        self._maximum_marks = max(1, maximum_marks)
        self._marks: OrderedDict[int, RevisionSnapshot] = OrderedDict()
        self.structured = False

    def attach(self, observer: object) -> bool:
        """Attach this tracker as a notification listener when the observer supports it."""
        attach = getattr(observer, "on_notification", None)
        if not callable(attach):
            return False
        try:
            attach(self.record_notification)
        except Exception:  # attaching crosses an injected observer boundary
            return False
        self.structured = True
        return True

    def record_notification(self, notification: ObservedNotification) -> None:
        """Record one observer notification in the persistent desktop state."""
        if not isinstance(notification, ObservedNotification) or notification.pid != self.pid:
            return
        self.state.record_notification(
            self.pid,
            notification.name,
            notification.metadata,
            at=notification.at,
        )

    def record_mark(self, mark: int) -> None:
        """Remember the revisions at an observer mark before a read or action."""
        if isinstance(mark, bool) or not isinstance(mark, int):
            return
        self._marks[mark] = self.state.revision_snapshot(self.pid)
        self._marks.move_to_end(mark)
        while len(self._marks) > self._maximum_marks:
            self._marks.popitem(last=False)

    def revisions_at(self, mark: int, window: object = None) -> DesktopRevisions:
        """Return the target revisions as they were when `mark` was taken."""
        snapshot = self._marks.get(mark)
        if snapshot is None:
            return DesktopRevisions()
        self._marks.move_to_end(mark)
        return snapshot.combined(window)

    def structural_changed_since(self, mark: int, window: object = None) -> bool:
        """Whether structural revisions for this target changed after `mark`."""
        before = self.revisions_at(mark, window)
        after = self.state.revisions(self.pid, window)
        return before.structural() != after.structural()

    def record_connection(self, connected: bool) -> DesktopRevisions:
        """Record an observer loss or reconnect in the persistent state."""
        return self.state.record_connection(self.pid, connected)

    def observe_snapshot(self, snapshot: object) -> tuple[RevisionKind, ...]:
        """Record observed structural changes from a fresh snapshot."""
        return self.state.observe_snapshot(snapshot)

    def revisions(self, window: object = None, window_id: object | None = None) -> DesktopRevisions:
        """Return the current revisions for this process and window."""
        return self.state.revisions(self.pid, window, window_id)

    def capture_structural(self, window: object = None,
                           window_id: object | None = None) -> StructuralRevision:
        """Capture a structural revision token for this process and window."""
        return self.state.capture_structural(self.pid, window, window_id)

    def compare_structural(self, before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
        """Compare two structural revision tokens."""
        return self.state.compare_structural(before, after)

    def delta_since(self, before: StructuralRevision) -> StructuralDelta:
        """Compare a captured token with the current state."""
        return self.state.delta_since(before)

    def record_visual(self, window: object = None, at: float = 0.0,
                      window_id: object | None = None) -> DesktopRevisions:
        """Record a visual-only change for this process and window."""
        return self.state.record_visual(self.pid, window, at=at, window_id=window_id)
