from __future__ import annotations

import os
import secrets
import stat
import time
from collections.abc import Callable
from itertools import combinations

from .actions import VERBS
from .desktopstate.enums import STRUCTURAL_KINDS
from .privatelog import append_jsonl, is_owned_regular
from .result import DONE, DRY, FAILED, NOOP, REFUSED, STALE, STOPPED
from .session_types import Report

MARKER_NAME = "debug.active"
LOG_NAME = "debug.jsonl"
ACTIVE_WINDOW_SECONDS = 10.0
RUN_BYTES = 8
MARKER_MODE = 0o600
GROUP_OR_OTHER_WRITE_BITS = stat.S_IWGRP | stat.S_IWOTH
STATUSES = frozenset({DONE, FAILED, STALE, REFUSED, STOPPED, DRY, NOOP})
BASE_REASONS = frozenset({
    "stopped", "geometry", "missing_view", "watch_lost", "identity", "capture_lost", "region", "content",
    "query_changed", "selection", "refresh_failed", "destination", "changed_during_refresh", "unstable_refresh",
    "observer_lost", "missing_revision", "changed_during_read", "structure_focus", "structure_window",
    "structure_geometry", "structure_content", "structure_dialog", "chain_target", "chain", "generation",
})


def _allowed_reasons() -> frozenset[str]:
    multi_kind = (
        "structure_" + "_".join(kind.value for kind in kinds)
        for kind_count in range(2, len(STRUCTURAL_KINDS) + 1)
        for kinds in combinations(STRUCTURAL_KINDS, kind_count)
    )

    return BASE_REASONS | frozenset(multi_kind)


REASONS = _allowed_reasons()


def outcome_status(report: Report) -> str:
    """Return the fixed result code that describes how a command ended."""
    if report.stopped:
        return STOPPED
    if report.refused:
        return REFUSED
    if report.error:
        return FAILED

    return DONE if report.finished else NOOP


def _is_private_directory(directory: os.stat_result) -> bool:
    if not stat.S_ISDIR(directory.st_mode):
        return False

    getuid = getattr(os, "getuid", None)
    if getuid is not None and directory.st_uid != getuid():
        return False

    if os.name != "posix":
        return True

    return directory.st_mode & GROUP_OR_OTHER_WRITE_BITS == 0


def _marker_is_active(folder: str, now: float) -> bool:
    try:
        marker = os.lstat(os.path.join(folder, MARKER_NAME))
    except OSError:
        return False

    age = now - marker.st_mtime
    if (not is_owned_regular(marker) or marker.st_size != 0
            or stat.S_IMODE(marker.st_mode) != MARKER_MODE
            or age < 0.0 or age > ACTIVE_WINDOW_SECONDS):
        return False

    try:
        directory = os.lstat(folder)
    except OSError:
        return False

    return _is_private_directory(directory)


class DebugTrace:
    def __init__(self, log_path: str, clock: Callable[[], float] = time.time,
                 monotonic: Callable[[], float] = time.perf_counter) -> None:
        folder = os.path.dirname(os.path.normpath(log_path)) or "."
        self._folder = folder
        self._output_path = os.path.join(folder, LOG_NAME)
        self._clock = clock
        self._monotonic = monotonic
        self._run = ""
        self._enabled = False
        self._started = 0.0
        self._turn = 0
        self._step = 0

    def _elapsed_ms(self) -> float:
        return round(max(0.0, (self._monotonic() - self._started) * 1e3), 1)

    def _begin(self, now: float) -> None:
        if not _marker_is_active(self._folder, now):
            return

        self._enabled = True
        self._run = secrets.token_hex(RUN_BYTES)
        self._started = self._monotonic()
        self._write("start", now, 0.0)

    def _emit(self, event: str, *, verb: str | None = None, status: str | None = None,
              reason: str | None = None) -> None:
        now = self._clock()
        if not _marker_is_active(self._folder, now):
            return

        self._write(event, now, self._elapsed_ms(), verb=verb, status=status, reason=reason)

    def _write(self, event: str, now: float, elapsed_ms: float, *, verb: str | None = None,
               status: str | None = None, reason: str | None = None) -> None:
        row: dict[str, object] = {"time": round(now, 3), "event": event, "run": self._run,
                                  "turn": self._turn, "step": self._step, "elapsed_ms": elapsed_ms}
        if verb in VERBS:
            row["verb"] = verb
        if status in STATUSES:
            row["status"] = status
        if reason in REASONS:
            row["reason"] = reason

        append_jsonl(self._output_path, row)

    def plan(self, turn: int) -> None:
        """Record the planner turn about to start."""
        if not self._enabled:
            return

        self._turn, self._step = turn, 0
        self._emit("plan")

    def dispatch(self, verb: str) -> None:
        """Record an action about to be handed to the executor."""
        if not self._enabled:
            return

        self._step += 1
        self._emit("dispatch", verb=verb)

    def result(self, verb: str, status: str, reason: str | None = None) -> None:
        """Record the executor outcome for the current step."""
        if not self._enabled:
            return

        self._emit("result", verb=verb, status=status, reason=reason)

    def rejected(self, verb: str, status: str, reason: str | None = None) -> None:
        """Record an action outcome that ended before the executor."""
        if not self._enabled:
            return

        self._step += 1
        self._emit("result", verb=verb, status=status, reason=reason)

    def end(self, status: str) -> None:
        """Record how the command ended."""
        if not self._enabled:
            return

        self._emit("end", status=status)


def trace_for(log_path: str, *, clock: Callable[[], float] = time.time,
              monotonic: Callable[[], float] = time.perf_counter) -> DebugTrace:
    """Return a debug trace for the session log, opted in only by a fresh private marker."""
    trace = DebugTrace(log_path, clock, monotonic)
    trace._begin(clock())

    return trace
