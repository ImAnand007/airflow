from __future__ import annotations

from collections.abc import Callable

from ..actions import Action
from ..desktopstate.guard import StructuralGuard, StructuralReads, visual_sink
from ..perception.capture import Source, read_view, start_watch, view_of
from ..perception.regions import INDEPENDENT_VERBS, regions_for
from ..perception.watch import Watch
from ..picturebudget import PictureContext, capture_context, take_context
from ..picturescreen import Captured, PictureScreen
from ..snapshot import Snapshot
from .freshness import is_current_target


class LiveObservation:
    def __init__(self, screen: PictureScreen, stopped: Callable[[], bool],
                 reads: StructuralReads | None = None) -> None:
        self._screen = screen
        self._stopped = stopped
        self._reads = reads
        self._structural = StructuralGuard()
        self._bound: Snapshot | None = None
        self._context: PictureContext | None = None
        self._watch: Watch | None = None

    def clear(self) -> None:
        """Close the active watch and forget every bound baseline."""
        self._close_watch()
        self._structural.clear()
        self._bound = None
        self._context = None

    def bind(self, snapshot: Snapshot) -> bool:
        """Bind a fresh accessibility resolution and report whether the previous evidence was current."""
        previous_current = self._bound is None or not self.has_changed()
        self.clear()
        if self._is_stopped():
            return False

        self._bound = snapshot
        self._structural.arm(snapshot, self._reads)
        if not self._structural.is_current():
            previous_current = False
        if not self._screen.is_enabled():
            return previous_current

        context = capture_context(snapshot)
        self._context = context
        if context is None:
            return previous_current and self._structural.is_current()

        initial = read_view(self._screen, context)
        previous_current = previous_current and self._structural.is_current()
        if initial is None or self._is_stopped():
            return previous_current and self._structural.is_current()

        self._watch = start_watch(self._screen, Source(context, initial), self._stopped,
                                  on_visual_change=visual_sink(self._reads, context))

        return previous_current and self._structural.is_current()

    def on_capture(self, context: PictureContext, captured: Captured) -> None:
        """Use a verified remote candidate as baseline only while no resolution is bound."""
        if self._bound is not None or self._is_stopped() or not self._screen.is_enabled():
            return

        view = view_of(captured)
        if view is None or self._is_stopped():
            return

        self._close_watch()
        self._context = context
        self._watch = start_watch(self._screen, Source(context, view), self._stopped,
                                  on_visual_change=visual_sink(self._reads, context))

    def has_changed(self) -> bool:
        """Whether meaningful pixels or structure changed, the watch was lost, or a stop was raised."""
        if self._is_stopped():
            return True
        if not self._structural.is_current():
            return True

        watch = self._watch
        if watch is None:
            return False

        return watch.has_changed()

    def is_current(self, action: Action, fresh: Snapshot) -> bool:
        """Whether an action may run against the fresh read and surviving visual evidence."""
        if self._is_stopped():
            return False
        if _is_independent(action):
            return True
        dispatch = StructuralGuard()
        dispatch.arm(fresh, self._reads)
        if not dispatch.is_current() or not self._structural.is_current():
            return False

        planned = self._bound
        if planned is not None and not is_current_target(action, planned, fresh):
            return False

        regions = regions_for(action, planned if planned is not None else fresh)
        if regions is None:
            return False

        watch = self._watch
        if watch is None:
            return self._is_current_without_watch(action, fresh, planned) and dispatch.is_current()

        if self._context is None or not _matches_snapshot(self._context, fresh):
            return False
        if watch.is_lost():
            return False
        if not watch.is_current(regions):
            return False

        return self._structural.is_current() and dispatch.is_current()

    def _is_current_without_watch(self, action: Action, fresh: Snapshot,
                                  planned: Snapshot | None) -> bool:
        if planned is not None:
            current = self._matches_context(fresh)
        elif not _is_targetless(action):
            current = False
        else:
            current = is_current_target(action, fresh, fresh)

        return current and self._structural.is_current()

    def _matches_context(self, fresh: Snapshot) -> bool:
        context = self._context
        if context is None:
            return True

        return _matches_snapshot(context, fresh)

    def _close_watch(self) -> None:
        watch, self._watch = self._watch, None
        if watch is not None:
            watch.close()

    def _is_stopped(self) -> bool:
        try:
            return bool(self._stopped())
        except Exception:  # A raising stop signal must fail closed so no action can run.
            return True


def _is_targetless(action: Action) -> bool:
    return action.target is None and action.target2 is None


def _is_independent(action: Action) -> bool:
    if action.verb not in INDEPENDENT_VERBS:
        return False

    return (action.target is None and action.target2 is None and action.start is None
            and action.end is None and action.dx is None and action.dy is None)


def _matches_snapshot(context: PictureContext, fresh: Snapshot) -> bool:
    current = take_context(fresh)
    if current is None:
        return False

    identity = (current.pid, current.bundle_id, current.window, current.binding)
    planned = (context.pid, context.bundle_id, context.window, context.binding)
    if identity != planned:
        return False

    return fresh.dialog == context.dialog
