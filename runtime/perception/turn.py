from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypeGuard

from ..actions import Action
from ..desktopstate.guard import StructuralGuard, StructuralReads, visual_sink
from ..frames.schema import Thumbnail
from ..ground import is_finite, is_frame
from ..picturebudget import PictureContext, take_context
from ..snapshot import Snapshot
from .regions import INDEPENDENT_VERBS, regions_for
from .schema import View

if TYPE_CHECKING:
    from ..picturescreen import PictureScreen
    from .watch import Watch


class WatchCreator(Protocol):
    def __call__(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """Return a started watch for the screen identity bound to the turn."""


@dataclass(frozen=True)
class _Bound:
    context: PictureContext
    watch: Watch


class VisualTurn:
    def __init__(self, stopped: Callable[[], bool],
                 watch_factory: WatchCreator | None = None,
                 reads: StructuralReads | None = None) -> None:
        self._stopped = stopped
        self._watch_factory = watch_factory
        self._reads = reads
        self._structural = StructuralGuard()
        self._armed = False
        self._bound: _Bound | None = None

    def arm(self, snapshot: Snapshot, reads: StructuralReads | None = None) -> None:
        """Capture the structural revisions of a fresh read for this turn."""
        if reads is not None:
            self._reads = reads
        self._structural.arm(snapshot, self._reads)

    def begin(self, screen: PictureScreen, snapshot: Snapshot, initial: View | None) -> None:
        """Arm the guard for one visual turn bound to this snapshot and view."""
        self._close_watch()
        self._armed = True
        if self._is_stopped() or not _is_valid_view(initial):
            return

        context = take_context(snapshot)
        if context is None:
            return

        watch = self._create_watch(screen, context, initial)
        self._bound = _Bound(context, watch)

    def is_current(self, action: Action, snapshot: Snapshot,
                   origin: list[float] | None = None) -> bool:
        """Return whether the action still matches the evidence bound to the turn."""
        if not self._armed and not self._structural.is_engaged:
            return True
        if self._is_stopped():
            return False
        if not self._armed:
            if action.verb in INDEPENDENT_VERBS:
                return regions_for(action, snapshot, origin) is not None
            return self._structural.is_current()

        regions = regions_for(action, snapshot, origin)
        if regions is None:
            return False
        if not regions and action.verb in INDEPENDENT_VERBS:
            return True
        if not self._structural.is_current():
            return False
        bound = self._bound
        if bound is None or bound.watch.is_lost():
            return False
        if not self._identity_holds(snapshot, bound):
            return False
        if not bound.watch.is_current(regions):
            return False

        return self._structural.is_current()

    def close(self) -> None:
        """Disarm the turn and stop its watch; repeated calls do nothing."""
        self._armed = False
        self._close_watch()
        self._structural.clear()

    def _close_watch(self) -> None:
        bound = self._bound
        self._bound = None
        if bound is not None:
            bound.watch.close()

    def _is_stopped(self) -> bool:
        """Treat a failing stop callback as a stop request."""
        try:
            return bool(self._stopped())
        except Exception:
            return True

    def _create_watch(self, screen: PictureScreen, context: PictureContext,
                      initial: View) -> Watch:
        if self._watch_factory is not None:
            return self._watch_factory(screen, context, initial)

        from .capture import Source, start_watch

        return start_watch(screen, Source(context, initial), self._stopped,
                                  on_visual_change=visual_sink(self._reads, context))

    def _identity_holds(self, snapshot: Snapshot, bound: _Bound) -> bool:
        if snapshot.dialog != bound.context.dialog:
            return False

        current = take_context(snapshot)
        if current is None:
            return False

        before = bound.context
        return (before.pid == current.pid and before.bundle_id == current.bundle_id
                and before.window == current.window and before.binding == current.binding)


def _is_valid_view(view: object) -> TypeGuard[View]:
    if not isinstance(view, View):
        return False
    if isinstance(view.number, bool) or not isinstance(view.number, int) or view.number <= 0:
        return False
    if not is_frame(view.frame):
        return False

    return _is_valid_thumbnail(view.thumbnail)


def _is_valid_thumbnail(thumbnail: object) -> bool:
    if not isinstance(thumbnail, Thumbnail):
        return False

    size = thumbnail.size
    if not isinstance(size, (tuple, list)) or len(size) != 2:
        return False

    width, height = size
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        return False
    if not is_finite(thumbnail.scale) or thumbnail.scale <= 0:
        return False

    return isinstance(thumbnail.pixels, bytes) and len(thumbnail.pixels) == width * height
