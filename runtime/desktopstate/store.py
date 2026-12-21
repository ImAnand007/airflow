from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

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
    normalize_window,
)

DEFAULT_MAXIMUM_PROCESSES = 16
DEFAULT_MAXIMUM_WINDOWS_PER_PROCESS = 16
ZERO_REVISIONS = DesktopRevisions()


@dataclass
class _WindowTarget:
    epoch: int
    revisions: DesktopRevisions = field(default_factory=DesktopRevisions)
    observation: SnapshotStructure | None = None


@dataclass
class _Process:
    pid: int
    epoch: int
    revisions: DesktopRevisions = field(default_factory=DesktopRevisions)
    windows: OrderedDict[str, _WindowTarget] = field(default_factory=OrderedDict)
    next_window_epoch: int = 1
    observation: SnapshotStructure | None = None
    last_window: str | None = None
    dialog_open: bool = False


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
        self._processes: OrderedDict[int, _Process] = OrderedDict()
        self._next_process_epoch = 1
        self._generation = 1
        self._lock = threading.RLock()

    @property
    def occupancy(self) -> tuple[int, int]:
        """Return the number of tracked processes and window targets."""
        with self._lock:
            windows = sum(len(process.windows) for process in self._processes.values())
            return len(self._processes), windows

    def revisions(self, pid: int, window: str | None = None) -> DesktopRevisions:
        """Return the process and window revisions added together."""
        if not _positive_int(pid):
            return ZERO_REVISIONS
        key = normalize_window(window)
        with self._lock:
            process = self._processes.get(pid)
            if process is None:
                return ZERO_REVISIONS
            self._processes.move_to_end(pid)
            if key is None:
                return process.revisions
            target = process.windows.get(key)
            if target is None:
                return process.revisions
            process.windows.move_to_end(key)
            return process.revisions.added(target.revisions)

    def visual_revision(self, pid: int, window: str | None = None) -> int:
        """Return only the visual counter for a process or window."""
        return self.revisions(pid, window).visual

    def record(self, event: DesktopEvent) -> DesktopRevisions:
        """Record one classified event and return the target revisions after it."""
        if not isinstance(event, DesktopEvent):
            raise ValueError("event must be a DesktopEvent")
        with self._lock:
            process = self._process_for(event.pid, create=True)
            if event.window is None:
                process.revisions = process.revisions.bumped(event.kind)
                return process.revisions
            target = self._window_for(process, event.window, create=True)
            target.revisions = target.revisions.bumped(event.kind)
            return process.revisions.added(target.revisions)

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
            self._note_dialog(pid, notification)
        elif notification == "AXUIElementDestroyed" and self._dialog_is_open(pid):
            classification = Classification(RevisionKind.DIALOG, None)
        event = _event_from_classification(pid, notification, classification, at)
        if event is None:
            return None
        self.record(event)
        return event

    def record_visual(self, pid: int, window: str | None = None, at: float = 0.0) -> DesktopRevisions:
        """Record a visual-only change without touching structural revisions."""
        return self.record(DesktopEvent(pid, RevisionKind.VISUAL, window=window, at=at))

    def record_connection(self, pid: int, connected: bool) -> DesktopRevisions:
        """Record observer loss or reconnect, invalidating every structural revision."""
        if not _positive_int(pid) or not isinstance(connected, bool):
            raise ValueError("invalid connection identity")
        with self._lock:
            process = self._process_for(pid, create=True)
            for kind in STRUCTURAL_KINDS:
                process.revisions = process.revisions.bumped(kind)
            return process.revisions

    def observe_snapshot(self, snapshot: Snapshot) -> tuple[RevisionKind, ...]:
        """Compare a fresh snapshot's structure with the last observed one and bump changes."""
        structure = structure_of(snapshot)
        if structure is None:
            return ()
        with self._lock:
            process = self._process_for(structure.pid, create=True)
            changed: set[RevisionKind] = set()
            if process.last_window is not None and process.last_window != structure.window:
                process.revisions = process.revisions.bumped(RevisionKind.WINDOW)
                changed.add(RevisionKind.WINDOW)
            process.last_window = structure.window
            previous = self._previous_observation(process, structure.window)
            if previous is not None:
                kinds = structure.changed_kinds(previous)
                changed.update(self._apply_observed(process, structure.window, kinds))
            self._store_observation(process, structure.window, structure)
            return tuple(kind for kind in STRUCTURAL_KINDS if kind in changed)

    def capture_structural(self, pid: int, window: str | None = None) -> StructuralRevision:
        """Capture the structural revision token for one process and window."""
        key = normalize_window(window)
        if not _positive_int(pid):
            return StructuralRevision(-1, key, ZERO_REVISIONS, -self._generation, 0)
        with self._lock:
            process = self._processes.get(pid)
            if process is None:
                return StructuralRevision(pid, key, ZERO_REVISIONS, -self._generation, 0)
            process_epoch = process.epoch
            if key is None:
                return StructuralRevision(pid, key, process.revisions, process_epoch, 0)
            target = process.windows.get(key)
            if target is None:
                return StructuralRevision(pid, key, process.revisions, process_epoch, 0)
            revisions = process.revisions.added(target.revisions)
            return StructuralRevision(pid, key, revisions, process_epoch, target.epoch)

    def compare_structural(self, before: StructuralRevision, after: StructuralRevision) -> StructuralDelta:
        """Compare two structural revision tokens."""
        return compare_structural(before, after)

    def delta_since(self, before: StructuralRevision) -> StructuralDelta:
        """Compare a captured token with the current state of the same target."""
        return compare_structural(before, self.capture_structural(before.pid, before.window))

    def revision_snapshot(self, pid: int) -> RevisionSnapshot:
        """Return process and per-window revisions for a marker taken before a read."""
        with self._lock:
            process = self._processes.get(pid)
            if process is None:
                return RevisionSnapshot(ZERO_REVISIONS)
            windows = tuple((name, target.revisions) for name, target in process.windows.items())
            return RevisionSnapshot(process.revisions, windows)

    def forget(self, pid: int | None = None) -> None:
        """Forget one process or all processes while keeping old captures stale."""
        with self._lock:
            if pid is None:
                self._processes.clear()
                self._generation += 1
                return
            if self._processes.pop(pid, None) is not None:
                self._generation += 1

    def _process_for(self, pid: int, *, create: bool) -> _Process | None:
        process = self._processes.get(pid)
        if process is not None:
            self._processes.move_to_end(pid)
            return process
        if not create:
            return None
        while len(self._processes) >= self._max_processes:
            self._processes.popitem(last=False)
            self._generation += 1
        process = _Process(pid=pid, epoch=self._next_process_epoch)
        self._next_process_epoch += 1
        self._processes[pid] = process
        return process

    def _window_for(self, process: _Process, window: str, *, create: bool) -> _WindowTarget | None:
        target = process.windows.get(window)
        if target is not None:
            process.windows.move_to_end(window)
            return target
        if not create:
            return None
        while len(process.windows) >= self._max_windows:
            process.windows.popitem(last=False)
        target = _WindowTarget(epoch=process.next_window_epoch)
        process.next_window_epoch += 1
        process.windows[window] = target
        return target

    def _note_dialog(self, pid: int, notification: str) -> None:
        closed = notification in ("AXSheetClosed", "AXDialogClosed", "AXUIElementDestroyed")
        with self._lock:
            process = self._process_for(pid, create=True)
            if process is not None:
                process.dialog_open = not closed

    def _dialog_is_open(self, pid: int) -> bool:
        with self._lock:
            process = self._processes.get(pid)
            return bool(process is not None and process.dialog_open)

    def _previous_observation(self, process: _Process, window: str | None) -> SnapshotStructure | None:
        if window is None:
            return process.observation
        target = self._window_for(process, window, create=False)
        return None if target is None else target.observation

    def _store_observation(self, process: _Process, window: str | None, structure: SnapshotStructure) -> None:
        if window is None:
            process.observation = structure
            return
        target = self._window_for(process, window, create=True)
        if target is not None:
            target.observation = structure

    def _apply_observed(
        self,
        process: _Process,
        window: str | None,
        kinds: tuple[RevisionKind, ...],
    ) -> tuple[RevisionKind, ...]:
        applied: list[RevisionKind] = []
        for kind in kinds:
            if kind in (RevisionKind.WINDOW, RevisionKind.DIALOG) or window is None:
                process.revisions = process.revisions.bumped(kind)
            else:
                target = self._window_for(process, window, create=True)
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
        )
    except ValueError:
        return None


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
