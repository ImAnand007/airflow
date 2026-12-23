from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from ..actions import Action
from ..desktopstate.enums import RevisionKind
from ..desktopstate.guard import StructuralGuard, StructuralReads, visual_sink
from ..ground import is_frame
from ..longtask import signature
from ..ownstep import moves_lines
from ..picturebudget import PictureContext, take_context
from ..revision import NOTHING_DRAWN, located
from ..safety import classify, is_erase
from ..snapshot import Element, Snapshot
from . import editor, submit, targets
from .meaning import SELECTING_VERBS, Recheck, Rereads
from .regions import INDEPENDENT_VERBS, regions_for
from .repaint import (PlannedPoint, Repaint, are_own_keys, came_to_nothing, is_as_planned, is_insisted_on, is_same_place,
                      looks_the_same)
from .schema import Region, View
from .views import is_valid_view

if TYPE_CHECKING:
    from ..picturescreen import PictureScreen
    from .watch import Watch


class WatchCreator(Protocol):
    def __call__(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        """Return a started watch for the screen identity bound to the turn."""


FINAL_REASONS = frozenset({"stopped", "query_changed", "selection"})
REDRAWN_REASONS = frozenset({"region", "content", "changed_during_read", "changed_during_refresh", "unstable_refresh"})


@dataclass(frozen=True)
class _Bound:
    context: PictureContext
    watch: Watch
    frame: Region


class VisualTurn:
    def __init__(self, stopped: Callable[[], bool], watch_factory: WatchCreator | None = None,
                 reads: StructuralReads | None = None, repaint: Repaint = Repaint()) -> None:
        self._stopped = stopped
        self._repaint = repaint
        self._watch_factory = watch_factory
        self._reads = reads
        self._structural = StructuralGuard()
        self._armed = self._has_moved_lines = False
        self._bound: _Bound | None = None
        self._row: Element | None = None
        self._edit_matches: bool | None = None
        self._last: Action | None = None
        self._unseen = self._refused = None     # the last step while no list shows its effect; the last line not run
        self.reason = ""

    def arm(self, snapshot: Snapshot, reads: StructuralReads | None = None) -> None:
        """Capture the structural revisions of a fresh read for this turn."""
        self._row = self._edit_matches = self._last = self._unseen = None
        if reads is not None:
            self._reads = reads
        self._structural.arm(snapshot, self._reads)

    def after_step(self, action: Action, previous: Snapshot, fresh: Snapshot) -> None:
        """Bind one following key to the row or query that the last step touched."""
        self.arm(fresh)
        self._last = action
        self._unseen = action if signature(previous) == signature(fresh) else None
        self._row = targets.pressed_row(action, previous)
        self._edit_matches = submit.edit_matches(action, previous, fresh)
        if self._edit_matches is None:
            self._edit_matches = editor.edit_matches(action, previous, fresh)

    def begin(self, screen: PictureScreen, snapshot: Snapshot, initial: View | None) -> None:
        """Arm the guard for one visual turn bound to this snapshot and view."""
        self._close_watch()
        self._armed, self._has_moved_lines = True, False
        can_watch = not self._is_stopped() and is_valid_view(initial)
        context = take_context(snapshot) if can_watch else None
        if context is None:
            return

        self._bound = _Bound(context, self._create_watch(screen, context, initial), initial.frame)

    def is_current(self, action: Action, snapshot: Snapshot, origin: list[float] | None = None) -> bool:
        """Return whether the action still matches the evidence bound to the turn."""
        self.reason = self._rejection(action, snapshot, origin)
        return not self.reason

    def _rejection(self, action: Action, snapshot: Snapshot, origin: list[float] | None) -> str:
        if not self._armed and not self._structural.is_engaged:
            return ""
        if self._is_stopped():
            return "stopped"
        if not self._armed:
            if action.verb in INDEPENDENT_VERBS:
                return "" if regions_for(action, snapshot, origin) is not None else "geometry"
            return self._structural.rejection()

        regions = regions_for(action, snapshot, origin)
        if regions is None:
            return "geometry"
        if not regions and action.verb in INDEPENDENT_VERBS:
            return ""
        rejection = self._structural.rejection()
        if rejection:
            return rejection
        bound = self._bound
        if bound is None:
            return "missing_view"
        if bound.watch.is_lost():
            return "watch_lost"
        if not is_same_place(bound.context, snapshot):
            return "identity"
        if not bound.watch.is_current(regions):
            return "capture_lost" if bound.watch.is_lost() else "region"

        return self._structural.rejection()

    def confirmed(self, action: Action, snapshot: Snapshot, origin: list[float] | None,
                  read: Callable[[], Snapshot]) -> Snapshot | None:
        """The screen the action may run on: this one, or a newer read where it means the same; else None."""
        read = Rereads(read)
        checked = self._confirmed(action, snapshot, origin, read)
        if checked is None and self.reason not in FINAL_REASONS:
            checked = self._reconfirmed(action, snapshot, origin, read)
        if checked is not None and self._bound and came_to_nothing(self._unseen, action, self._bound.watch):
            self.reason, checked = NOTHING_DRAWN, None
        self._refused = action if checked is None else None
        self._has_moved_lines |= checked is not None and moves_lines(action, checked)
        if checked is not None and action.verb in SELECTING_VERBS:
            self._last = located(action, snapshot, checked)     # nothing is read after it, so it is known from here

        return checked

    def _reconfirmed(self, action: Action, snapshot: Snapshot, origin: list[float] | None,
                     read: Rereads) -> Snapshot | None:
        if action.start is not None:
            planned = PlannedPoint(action, snapshot, origin, self._bound.context if self._bound else None)
            return snapshot if self._keeps_point(action, snapshot, origin) else self._repaint.on_what_came(planned, read)

        is_drawn_over = self.reason == "region" and action.target is not None
        if are_own_keys(self._last, action, snapshot) and self._bound and is_same_place(self._bound.context, snapshot):
            return snapshot
        settled = Recheck(self._structural, self._reads, read.read, self._is_stopped, self._last,
                          self._repaint.is_in_place, read.take()).settled(action, snapshot)
        return self._repaint.reached(action, snapshot, settled) if is_drawn_over else settled

    def _keeps_point(self, action: Action, snapshot: Snapshot, origin: list[float] | None) -> bool:
        bound, regions = self._bound, regions_for(action, snapshot, origin)
        if not bound or not is_same_place(bound.context, snapshot):
            return False
        has_a_dialog = RevisionKind.DIALOG.value in self._structural.rejection()
        if is_insisted_on(self._refused, action) or not has_a_dialog and looks_the_same(bound.watch, regions):
            return True

        last = None if self._has_moved_lines else self._last
        return bool(regions and self.reason in REDRAWN_REASONS and is_as_planned(last, action, bound.watch, regions)
                    and self._repaint.is_open_to(action, snapshot, origin))

    def _confirmed(self, action: Action, snapshot: Snapshot, origin: list[float] | None,
                   read: Callable[[], Snapshot]) -> Snapshot | None:
        enter = submit.is_enter(action)
        if self._edit_matches is False and (enter or editor.names_textarea(action, snapshot)):
            self.reason = "query_changed"
            return None
        row = self._row if is_erase(action) else None
        if row is not None and not targets.selected_only(row, snapshot):
            self.reason = "selection"
            return None
        if (row is None and editor.names_textarea(action, snapshot)
                and regions_for(action, snapshot) == ()):
            return None
        if self.is_current(action, snapshot, origin):
            return snapshot
        if not self._bound or not self._structural.is_engaged or self._is_stopped() or self._bound.watch.is_lost():
            return None

        if row is not None and "+" in (action.text or ""):
            return None
        field = submit.focused_field(snapshot) if enter else None
        native = editor.follow_up(action, snapshot) if row is None and field is None else None
        if native is not None:
            return self._confirm_native_editor(action, snapshot, read)
        if self.reason == "content" and (action.verb != "key" or row is not None or field is not None):
            fresh = self._refresh(action, snapshot, read)
            if fresh is None:
                return None
            if self.is_current(action, fresh, origin):
                return fresh
            snapshot = fresh

        if self.reason != "region" or not self._structural.is_current():
            return None
        if row or (field and self._edit_matches):
            return self._confirm_change(action, snapshot, read)
        if not field and not targets.focused_editor(action, snapshot):
            return None
        return self._confirm_editor(action, snapshot, read)

    def _refresh(self, action: Action, snapshot: Snapshot, read: Callable[[], Snapshot]) -> Snapshot | None:
        try:
            fresh = read()
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            self.reason = "refresh_failed"
            return None

        bound = self._bound
        if self._is_stopped() or not bound or not targets.match_destination(action, snapshot, fresh, bound.frame):
            self.reason = "destination"
            return None
        if self._structural.rejection() not in ("", "content"):
            self.reason = "changed_during_refresh"
            return None
        self._structural.arm(fresh, self._reads)
        if not self._structural.is_engaged or not self._structural.is_current():
            self.reason = "unstable_refresh"
            return None
        return fresh

    def _confirm_editor(self, action: Action, snapshot: Snapshot, read: Callable[[], Snapshot]) -> Snapshot | None:
        bound, regions = self._bound, regions_for(action, snapshot)
        if not bound or not regions or not bound.watch.only_caret(regions[0]):
            return None
        fresh = self._refresh(action, snapshot, read)
        if not fresh or not is_same_place(bound.context, fresh) or not bound.watch.is_current(()):
            return None
        if not bound.watch.only_caret(regions[0]) or not self._structural.is_current() or self._is_stopped():
            return None
        return fresh

    def _confirm_native_editor(self, action: Action, snapshot: Snapshot,
                               read: Callable[[], Snapshot]) -> Snapshot | None:
        target, bound = editor.follow_up(action, snapshot), self._bound
        region = editor.region_of(target) if target is not None else None
        if not target or not bound or region is None or self.reason not in ("content", "region"):
            return None
        if self._edit_matches is not True or regions_for(action, snapshot) != (region,):
            return None
        if submit.is_enter(action):
            if classify(action, snapshot) is not None:
                return None
            return self._confirm_change(action, snapshot, read)
        if self.reason == "region" and bound.watch.only_caret(region):
            return self._confirm_editor(action, snapshot, read)

        return self._confirm_change(action, snapshot, read)

    def _confirm_change(self, action: Action, snapshot: Snapshot, read: Callable[[], Snapshot]) -> Snapshot | None:
        row, bound = self._row if is_erase(action) else None, self._bound
        target = row or submit.focused_field(snapshot) or editor.follow_up(action, snapshot)
        if not target or not bound or not is_frame(target.frame):
            return None
        region = tuple(target.frame)
        if regions_for(action, snapshot) != (region,):
            return None
        fresh = None

        def verify() -> bool:
            nonlocal fresh
            fresh = self._refresh(action, snapshot, read)
            if fresh is None or not is_same_place(bound.context, fresh):
                return False
            return row is None or targets.selected_only(row, fresh)

        if not bound.watch.stable_region(region, verify):
            return None
        return fresh if self._structural.is_current() and not self._is_stopped() else None

    def close(self) -> None:
        """Disarm the turn and stop its watch; repeated calls do nothing."""
        self._armed, self._row, self._edit_matches = False, None, None
        self._close_watch()
        self._structural.clear()

    def _close_watch(self) -> None:
        bound, self._bound = self._bound, None
        if bound is not None:
            bound.watch.close()

    def _is_stopped(self) -> bool:
        """Treat a failing stop callback as a stop request."""
        try:
            return bool(self._stopped())
        except Exception:
            return True

    def _create_watch(self, screen: PictureScreen, context: PictureContext, initial: View) -> Watch:
        if self._watch_factory is not None:
            return self._watch_factory(screen, context, initial)

        from .capture import Source, start_watch

        on_visual_change = visual_sink(self._reads, context)
        return start_watch(screen, Source(context, initial), self._stopped, on_visual_change=on_visual_change)
