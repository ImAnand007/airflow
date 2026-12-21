from __future__ import annotations

from collections.abc import Callable

from .desktopstate.guard import record_revision
from .snapshot import Snapshot


class SessionReads:
    def _read_front(self, heard: object) -> Snapshot:
        if isinstance(heard, tuple):
            return super()._read_front(heard)

        def read() -> Snapshot:
            return super(SessionReads, self)._read_front(heard)

        return self._read_recorded(read)

    def _window_only(self) -> Snapshot:
        from . import axtree

        return self._read_recorded(
            lambda: axtree.capture(self.reader, menus=False, max_nodes=600, budget_s=0.4))

    def _read_recorded(self, capture: Callable[[], Snapshot]) -> Snapshot:
        started = self._listen(None, front=True)
        snapshot = capture()
        if started is not None:
            watch, mark = started
            record_revision(snapshot, watch, start_mark=mark)

        return snapshot
