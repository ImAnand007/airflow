from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from ..snapshot import Snapshot
from .enums import RevisionKind
from .observe import window_key_for
from .schema import StructuralDelta, StructuralRevision, window_key

if TYPE_CHECKING:
    from ..picturebudget import PictureContext

REVISION_KEY = "structural_revision"


class StructuralWatch(Protocol):
    @property
    def alive(self) -> bool: ...

    @property
    def is_structured(self) -> bool: ...

    def mark(self) -> int: ...

    def observe_read(self, snapshot: Snapshot, window: object, mark: int) -> tuple[StructuralRevision, bool]: ...

    def delta_since(self, before: StructuralRevision) -> StructuralDelta: ...



class StructuralReads(Protocol):
    def watch(self, pid: int) -> StructuralWatch: ...

    def record_visual(self, pid: int, window: object = None) -> object: ...


def visual_sink(reads: StructuralReads | None, context: PictureContext) -> Callable[[], None] | None:
    """Report pixel changes against the identity that started the watch."""
    if reads is None:
        return None
    key = window_key(context.window, context.binding.window)

    def changed() -> None:
        reads.record_visual(context.pid, key)

    return changed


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

    try:
        mark = start_mark if start_mark is not None else watch.mark()
        token, changed = watch.observe_read(snapshot, window_key_for(snapshot), mark)
        is_stale = is_stale or changed or token.pid != _target(snapshot)
    except Exception:  # A watcher that cannot register the read leaves it unvouched.
        return None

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
        return self._stale or self._watch is not None

    def arm(self, snapshot: Snapshot, reads: StructuralReads | None) -> None:
        """Capture the structural revisions of a fresh read before evidence can change."""
        self.clear()
        if reads is None:
            return

        pid = _target(snapshot)
        if pid is None:
            return

        recorded = recorded_revision(snapshot)
        try:
            watch = reads.watch(pid)
        except Exception:  # Previously observed reads cannot survive losing their watcher.
            self._stale = recorded is not None
            return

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
        return not self.rejection()

    def rejection(self) -> str:
        """Return a content-free reason for declining a read, or an empty string."""
        if self._watch is None:
            return "observer_lost" if self._stale else ""
        if not _is_listening(self._watch):
            return "observer_lost"
        if self._token is None:
            return "missing_revision"
        if self._stale:
            return "changed_during_read"

        try:
            delta = self._watch.delta_since(self._token)
        except Exception:  # a watcher that cannot be asked is not evidence
            return "observer_lost"

        if delta.unchanged:
            return ""
        if delta.changed == (RevisionKind.CONTENT,):
            return "content"
        return "structure_" + "_".join(kind.value for kind in delta.changed)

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


def recorded_revision(snapshot: Snapshot) -> RecordedRevision | None:
    """Return the evidence captured with this read, when available."""
    if not isinstance(snapshot.stats, dict):
        return None
    recorded = snapshot.stats.get(REVISION_KEY)

    return recorded if isinstance(recorded, RecordedRevision) else None


def _is_listening(watch: StructuralWatch) -> bool:
    return bool(getattr(watch, "alive", False)) and bool(getattr(watch, "is_structured", False))
