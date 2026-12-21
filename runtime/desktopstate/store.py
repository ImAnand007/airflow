from __future__ import annotations

import threading
from collections import OrderedDict

from ..snapshot import Snapshot
from .classify import Classification, classify_observation
from .compare import compare_structural
from .enums import STRUCTURAL_KINDS, RevisionKind
from .observe import SnapshotStructure, structure_of
from .schema import (
    DesktopEvent,
    DesktopRevisions,
    NotificationMetadata,
    RevisionSnapshot,
    StructuralDelta,
    StructuralRevision,
    WindowKey,
    window_key,
)
from .tokens import CaptureRequest, capture_token
from .visuals import VisualCounts
from .windows import Process, WindowBook, explicit_key, requested_title

DEFAULT_MAXIMUM_PROCESSES = 16
DEFAULT_MAXIMUM_WINDOWS_PER_PROCESS = 16
ZERO_REVISIONS = DesktopRevisions()


class DesktopState:
    def __init__(
        self,
        max_processes: int = DEFAULT_MAXIMUM_PROCESSES,
        max_windows_per_process: int = DEFAULT_MAXIMUM_WINDOWS_PER_PROCESS,
    ) -> None:
        if not _positive_int(max_processes) or not _positive_int(max_windows_per_process):
            raise ValueError("state bounds must be positive integers")
        self._max_processes = max_processes
        self._max_windows = max_windows_per_process
        self._processes: OrderedDict[int, Process] = OrderedDict()
        self._visual = VisualCounts(max_processes * (max_windows_per_process + 1))
        self._next_process_epoch = 1
        self._generation = 1
        self._lock = threading.RLock()

    @property
    def occupancy(self) -> tuple[int, int]:
        """Return the number of tracked processes and window targets."""
        with self._lock:
            windows = sum(len(process.windows) for process in self._processes.values())
            return len(self._processes), windows

    def revisions(self, pid: int, window: object = None,
                  window_id: object | None = None) -> DesktopRevisions:
        """Return the process and window revisions added together."""
        if not _positive_int(pid):
            return ZERO_REVISIONS
        with self._lock:
            process = self._processes.get(pid)
            structural = process.revisions if process is not None else ZERO_REVISIONS
            keys: list[WindowKey] = []
            if process is not None:
                self._processes.move_to_end(pid)
                keys = process.windows.matching_keys(window, window_id)
                for key in keys:
                    process.windows.items.move_to_end(key)
                    structural = structural.added(process.windows.items[key].revisions)
            visual = self._visual.count_for(pid, window, window_id, keys)
            return structural.bumped(RevisionKind.VISUAL, visual)

    def visual_revision(self, pid: int, window: object = None,
                        window_id: object | None = None) -> int:
        """Return only the visual counter for a process or window."""
        return self.revisions(pid, window, window_id).visual

    def record(self, event: DesktopEvent) -> DesktopRevisions:
        """Record one classified event and return the target revisions after it."""
        if not isinstance(event, DesktopEvent):
            raise ValueError("event must be a DesktopEvent")
        with self._lock:
            if event.kind is RevisionKind.VISUAL:
                process = self._processes.get(event.pid)
                key = self._visual_key(process, event.window, event.window_id)
                self._visual.bump(event.pid, key)
                return self.revisions(event.pid, key)
            process = self._process_for(event.pid, create=True)
            key = process.windows.canonical(window_key(event.window, event.window_id))
            if key is None:
                process.revisions = process.revisions.bumped(event.kind)
                return self.revisions(event.pid)
            target = process.windows.target(key, create=True)
            target.revisions = target.revisions.bumped(event.kind)
            return self.revisions(event.pid, key)

    def record_notification(
        self,
        pid: int,
        notification: str,
        metadata: NotificationMetadata | None = None,
        at: float = 0.0,
    ) -> DesktopEvent | None:
        """Classify and record one accessibility notification, ignoring malformed identity."""
        if not _positive_int(pid) or not isinstance(notification, str):
            return None
        if metadata is not None and not isinstance(metadata, NotificationMetadata):
            return None
        classification = classify_observation(notification, metadata)
        if classification.kind is RevisionKind.DIALOG:
            self._update_dialog(pid, notification, metadata)
        elif self._dialog_closes(pid, notification, metadata):
            classification = Classification(RevisionKind.DIALOG)
            self._update_dialog(pid, notification, metadata)
        event = _event_from_classification(pid, notification, classification, at)
        if event is None:
            return None
        self.record(event)
        return event

    def record_visual(self, pid: int, window: object = None, at: float = 0.0,
                      window_id: object | None = None) -> DesktopRevisions:
        """Record a visual-only change without touching structural revisions."""
        if not _positive_int(pid):
            raise ValueError("pid must be a positive integer")
        if window is not None and not isinstance(window, (str, WindowKey)):
            raise ValueError("window must be text, a window key or None")
        with self._lock:
            process = self._processes.get(pid)
            key = self._visual_key(process, window, window_id)
            self._visual.bump(pid, key)
            return self.revisions(pid, window, window_id)

    def record_connection(self, pid: int, connected: bool) -> DesktopRevisions:
        """Record observer loss or reconnect, invalidating every structural revision."""
        if not _positive_int(pid) or not isinstance(connected, bool):
            raise ValueError("invalid connection identity")
        with self._lock:
            process = self._process_for(pid, create=True)
            for kind in STRUCTURAL_KINDS:
                process.revisions = process.revisions.bumped(kind)
            return self.revisions(pid)

    def observe_snapshot(self, snapshot: Snapshot) -> tuple[RevisionKind, ...]:
        """Compare a fresh snapshot's structure with the last observed one and bump changes."""
        structure = structure_of(snapshot)
        if structure is None:
            return ()
        with self._lock:
            process = self._process_for(structure.pid, create=True)
            changed: set[RevisionKind] = set()
            key = process.windows.rekey(structure.window_key)
            if process.last_window is not None and process.last_window != key:
                process.revisions = process.revisions.bumped(RevisionKind.WINDOW)
                changed.add(RevisionKind.WINDOW)
            process.last_window = key
            previous = process.windows.previous_observation(key, process.observation)
            if previous is not None:
                kinds = structure.changed_kinds(previous)
                if RevisionKind.WINDOW in changed:
                    kinds = tuple(kind for kind in kinds if kind is not RevisionKind.WINDOW)
                changed.update(self._apply_observed(process, key, kinds))
            self._store_observation(process, key, structure)
            return tuple(kind for kind in STRUCTURAL_KINDS if kind in changed)

    def observe_read(self, snapshot: Snapshot, pid: int, window: object,
                     since: DesktopRevisions) -> tuple[StructuralRevision, bool]:
        """Observe a read atomically and return its baseline token and whether it was stale."""
        with self._lock:
            before = self.revisions(pid, window)
            stale = before.structural() != since.structural()
            self.observe_snapshot(snapshot)
            return self.capture_structural(pid, window), stale

    def capture_structural(self, pid: int, window: object = None,
                           window_id: object | None = None) -> StructuralRevision:
        """Capture the structural revision token for one process and window."""
        title = requested_title(window, window_id)
        exact = explicit_key(window, window_id)
        if not _positive_int(pid):
            return StructuralRevision(-1, title, ZERO_REVISIONS, -self._generation, 0, exact)
        with self._lock:
            process = self._processes.get(pid)
            if process is None:
                return StructuralRevision(pid, title, ZERO_REVISIONS, -self._generation, 0, exact)
            process_epoch = process.epoch
            if window is None and window_id is None:
                return StructuralRevision(pid, None, self.revisions(pid), process_epoch, 0)
            request = CaptureRequest(title, window, window_id, exact)
            return capture_token(self, process, request)

    def compare_structural(self, before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
        """Compare two structural revision tokens."""
        return compare_structural(before, after)

    def delta_since(self, before: StructuralRevision) -> StructuralDelta:
        """Compare a captured token with the current state of the same target."""
        window = before.window_key if before.window_key is not None else before.window
        return compare_structural(before, self.capture_structural(before.pid, window))

    def revision_snapshot(self, pid: int) -> RevisionSnapshot:
        """Return process and per-window revisions for a marker taken before a read."""
        with self._lock:
            process = self._processes.get(pid)
            if process is None:
                return RevisionSnapshot(ZERO_REVISIONS)
            return RevisionSnapshot(process.revisions, process.windows.snapshot())

    def forget(self, pid: int | None = None) -> None:
        """Forget one process or all processes while keeping old captures stale."""
        with self._lock:
            self._visual.forget(pid)
            if pid is None:
                self._processes.clear()
                self._generation += 1
                return
            if self._processes.pop(pid, None) is not None:
                self._generation += 1

    def _process_for(self, pid: int, *, create: bool) -> Process | None:
        process = self._processes.get(pid)
        if process is not None:
            self._processes.move_to_end(pid)
            return process
        if not create:
            return None
        while len(self._processes) >= self._max_processes:
            self._processes.popitem(last=False)
            self._generation += 1
        process = Process(pid=pid, epoch=self._next_process_epoch, windows=WindowBook(self._max_windows))
        self._next_process_epoch += 1
        self._processes[pid] = process
        return process

    def _visual_key(self, process: Process | None, window: object,
                    window_id: object | None) -> WindowKey | None:
        existing = process.windows.items if process is not None else ()
        key = self._visual.key_for(window, window_id, existing)
        if process is not None and key is not None:
            return process.windows.rekey(key)
        return key

    def _update_dialog(self, pid: int, notification: str,
                       metadata: NotificationMetadata | None) -> None:
        with self._lock:
            process = self._process_for(pid, create=True)
            if process is not None:
                process.dialogs.apply(notification, metadata)

    def _dialog_closes(self, pid: int, notification: str,
                       metadata: NotificationMetadata | None) -> bool:
        with self._lock:
            process = self._processes.get(pid)
            return process is not None and process.dialogs.closes_on_destroyed(notification, metadata)

    def _store_observation(self, process: Process, key: WindowKey | None,
                           structure: SnapshotStructure) -> None:
        if key is None:
            process.observation = structure
            return
        process.windows.store_observation(key, structure)

    def _apply_observed(self, process: Process, key: WindowKey | None,
                        kinds: tuple[RevisionKind, ...]) -> tuple[RevisionKind, ...]:
        applied: list[RevisionKind] = []
        for kind in kinds:
            if kind in (RevisionKind.WINDOW, RevisionKind.DIALOG) or key is None:
                process.revisions = process.revisions.bumped(kind)
            else:
                target = process.windows.target(key, create=True)
                if target is not None:
                    target.revisions = target.revisions.bumped(kind)
            applied.append(kind)
        return tuple(applied)


def _event_from_classification(
    pid: int,
    notification: str,
    classification: Classification,
    at: float,
) -> DesktopEvent | None:
    try:
        return DesktopEvent(
            pid=pid,
            kind=classification.kind,
            window=classification.window,
            at=at,
            notification=notification,
            window_id=classification.window_id,
        )
    except ValueError:
        return None


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
