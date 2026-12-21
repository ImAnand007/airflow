from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..snapshot import Snapshot
from .schema import StructuralDelta, StructuralRevision, normalize_window

REVISION_KEY = "structural_revision"


class StructuralWatch(Protocol):
    @property
    def alive(self) -> bool: ...

    @property
    def is_structured(self) -> bool: ...

    def capture_structural(self, window: str | None = None) -> StructuralRevision: ...

    def delta_since(self, before: StructuralRevision) -> StructuralDelta: ...


class StructuralReads(Protocol):
    def watch(self, pid: int) -> StructuralWatch: ...


@dataclass(frozen=True, slots=True)
class RecordedRevision:
    token: StructuralRevision
    is_stale: bool = False


def record_revision(snapshot: Snapshot, watch: StructuralWatch, *, is_stale: bool = False) -> RecordedRevision | None:
    """Attach the structural revision of a fresh read to a snapshot before evidence can change."""
    if not isinstance(snapshot.stats, dict) or not _is_listening(watch):
        return None

    token = watch.capture_structural(normalize_window(snapshot.window))
    recorded = RecordedRevision(token, is_stale)
    snapshot.stats[REVISION_KEY] = recorded

    return recorded


class StructuralGuard:
    def __init__(self) -> None:
        self._watch: StructuralWatch | None = None
        self._token: StructuralRevision | None = None
        self._stale = False

    @property
    def is_engaged(self) -> bool:
        """Whether a listening observer vouched for the last armed read."""
        return self._watch is not None

    def arm(self, snapshot: Snapshot, reads: StructuralReads | None) -> None:
        """Capture the structural revisions of a fresh read before evidence can change."""
        self.clear()
        if reads is None:
            return

        target = _target(snapshot)
        if target is None:
            return

        pid, window = target
        try:
            watch = reads.watch(pid)
        except Exception:  # an unavailable watcher leaves the original read checks in place
            return

        recorded = _recorded(snapshot)
        if recorded is not None:
            self._watch = watch
            self._token = recorded.token
            self._stale = recorded.is_stale
            return

        if not _is_listening(watch):
            return

        self._watch = watch
        try:
            self._token = watch.capture_structural(window)
        except Exception:  # a watcher that cannot capture revisions fails closed below
            self._stale = True

    def is_current(self) -> bool:
        """Whether an armed read still has the structural revisions it was captured with."""
        if self._watch is None:
            return True
        if self._stale or self._token is None or not _is_listening(self._watch):
            return False

        try:
            return self._watch.delta_since(self._token).unchanged
        except Exception:  # a watcher that cannot be asked is not evidence
            return False

    def clear(self) -> None:
        """Forget the armed read."""
        self._watch = None
        self._token = None
        self._stale = False


def _target(snapshot: Snapshot) -> tuple[int, str | None] | None:
    app = snapshot.app if isinstance(snapshot.app, dict) else {}
    pid = app.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None

    return pid, normalize_window(snapshot.window)


def _recorded(snapshot: Snapshot) -> RecordedRevision | None:
    if not isinstance(snapshot.stats, dict):
        return None
    recorded = snapshot.stats.get(REVISION_KEY)

    return recorded if isinstance(recorded, RecordedRevision) else None


def _is_listening(watch: StructuralWatch) -> bool:
    return bool(getattr(watch, "alive", False)) and bool(getattr(watch, "is_structured", False))
