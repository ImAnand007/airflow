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

    def mark(self) -> int: ...

    def structural_changed_since(self, mark: int, window: str | None = None) -> bool: ...

    def capture_structural(self, window: str | None = None) -> StructuralRevision: ...

    def delta_since(self, before: StructuralRevision) -> StructuralDelta: ...

    def observe(self, snapshot: Snapshot) -> object: ...


class StructuralReads(Protocol):
    def watch(self, pid: int) -> StructuralWatch: ...


@dataclass(frozen=True, slots=True)
class ReadMark:
    watch: StructuralWatch
    mark: int


@dataclass(frozen=True, slots=True)
class RecordedRevision:
    token: StructuralRevision
    is_stale: bool = False


def mark_before_read(reads: StructuralReads | None, pid: object) -> ReadMark | None:
    """Take the structural mark of a process before an accessibility read."""
    if reads is None or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None

    try:
        watch = reads.watch(pid)
    except Exception:  # an unavailable watcher leaves the read without structural evidence
        return None

    if not _is_listening(watch):
        return None

    try:
        return ReadMark(watch, watch.mark())
    except Exception:  # a watcher that cannot mark leaves the read unvouched
        return None


def record_revision(snapshot: Snapshot, watch: StructuralWatch, *, is_stale: bool = False,
                    start_mark: int | None = None) -> RecordedRevision | None:
    """Attach the structural revision of a fresh read before evidence can change."""
    if not isinstance(snapshot.stats, dict) or not _is_listening(watch):
        return None

    window = normalize_window(snapshot.window)
    try:
        token = watch.capture_structural(window)
        if token.process_epoch < 0:
            watch.observe(snapshot)
            token = watch.capture_structural(window)
    except Exception:  # a watcher that cannot register a read or token leaves it unvouched
        return None

    if start_mark is not None:
        try:
            is_stale = is_stale or watch.structural_changed_since(start_mark, window)
        except Exception:  # a watcher that cannot answer makes the read stale
            is_stale = True

    recorded = RecordedRevision(token, is_stale)
    snapshot.stats[REVISION_KEY] = recorded

    return recorded


def record_read(snapshot: Snapshot, read_mark: ReadMark | None, *,
                is_stale: bool = False) -> RecordedRevision | None:
    """Attach the revision captured for a read that started at `read_mark`."""
    if read_mark is None:
        return None

    return record_revision(snapshot, read_mark.watch, is_stale=is_stale, start_mark=read_mark.mark)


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

        pid = _target(snapshot)
        if pid is None:
            return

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


def _target(snapshot: Snapshot) -> int | None:
    app = snapshot.app if isinstance(snapshot.app, dict) else {}
    pid = app.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None

    return pid


def _recorded(snapshot: Snapshot) -> RecordedRevision | None:
    if not isinstance(snapshot.stats, dict):
        return None
    recorded = snapshot.stats.get(REVISION_KEY)

    return recorded if isinstance(recorded, RecordedRevision) else None


def _is_listening(watch: StructuralWatch) -> bool:
    return bool(getattr(watch, "alive", False)) and bool(getattr(watch, "is_structured", False))
