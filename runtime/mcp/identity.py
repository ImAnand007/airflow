from __future__ import annotations

import threading
from dataclasses import dataclass

from ..actions import Action
from ..chain import ACTS_ON_NOTHING, STALE_CHAIN, follows
from ..result import DRY, NOOP, Result
from ..revision import STALE_READ, is_same_element, names_element
from ..snapshot import Snapshot

POINT_UNVERIFIED = "a point line needs a fresh pixel check, which this server does not perform"


@dataclass(frozen=True)
class Stale:
    detail: str


@dataclass(frozen=True)
class _Step:
    action: Action
    snapshot: Snapshot
    target_app: str
    new_tab: bool


class Identity:
    """The last observed screen and the previous line of one serialized batch."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._observed: Snapshot | None = None
        self._invalidated = False
        self._previous: _Step | None = None
        self._batch_depth = 0

    def remember(self, snapshot: Snapshot) -> None:
        """Keep the screen the last observation returned."""
        with self._lock:
            self._observed = snapshot
            self._invalidated = False

    def clear(self) -> None:
        """Forget the observed screen and any chained line."""
        with self._lock:
            self._observed = None
            self._invalidated = True
            self._previous = None

    def begin_batch(self) -> None:
        """Start a serialized batch without carrying a previous line into it."""
        with self._lock:
            self._batch_depth += 1
            if self._batch_depth == 1:
                self._previous = None

    def end_batch(self) -> None:
        """End a serialized batch, keeping a fresh post-act observation."""
        with self._lock:
            self._batch_depth = max(0, self._batch_depth - 1)
            if self._batch_depth == 0:
                self._previous = None

    def check(self, action: Action, fresh: Snapshot, is_live: bool) -> Stale | None:
        """The stale reason when this line may not run on the fresh read, else None."""
        with self._lock:
            if names_element(action):
                return self._check_target(action, fresh, is_live)
            return self._check_destination(action, fresh)

    def record(self, action: Action, snapshot: Snapshot, result: Result) -> None:
        """Remember this line as the one a later targetless line in the batch follows."""
        with self._lock:
            if self._batch_depth == 0 or not result.ok or result.status == DRY:
                return
            if result.status == NOOP or action.verb in ACTS_ON_NOTHING:
                return
            self._previous = _Step(action, snapshot, result.target_app, result.new_tab)

    def _check_target(self, action: Action, fresh: Snapshot, is_live: bool) -> Stale | None:
        if action.start is not None or action.end is not None:
            return Stale(POINT_UNVERIFIED)
        if self._observed is None:
            return Stale(STALE_READ) if is_live or self._invalidated else None
        if is_same_element(self._observed, fresh, action):
            return None

        return Stale(STALE_READ)

    def _check_destination(self, action: Action, fresh: Snapshot) -> Stale | None:
        previous = self._previous
        if previous is None:
            return None
        if follows(previous.snapshot, fresh, previous.action, action,
                   opened=previous.target_app, new_tab=previous.new_tab):
            return None

        return Stale(STALE_CHAIN)
