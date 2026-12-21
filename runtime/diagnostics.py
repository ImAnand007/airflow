from __future__ import annotations

import os
import secrets
import time
from collections.abc import Callable
from itertools import combinations

from . import diagnosticmarker
from .actions import VERBS
from .desktopstate.enums import STRUCTURAL_KINDS
from .privatelog import append_jsonl
from .result import DONE, DRY, FAILED, NOOP, REFUSED, STALE, STOPPED
from .session_types import Report

LOG_NAME = "debug.jsonl"
RUN_BYTES = 8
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

    def _elapsed_milliseconds(self) -> float:
        return round(max(0.0, (self._monotonic() - self._started) * 1e3), 1)

    def _begin(self, now: float) -> None:
        if not diagnosticmarker.is_active(self._folder, now):
            return

        self._enabled = True
        self._run = secrets.token_hex(RUN_BYTES)
        self._started = self._monotonic()
        self._write("start", now, 0.0)

    def _emit(self, event: str, *, verb: str | None = None, status: str | None = None,
              reason: str | None = None) -> None:
        now = self._clock()
        if not diagnosticmarker.is_active(self._folder, now):
            return

        self._write(event, now, self._elapsed_milliseconds(), verb=verb, status=status, reason=reason)

    def _write(self, event: str, now: float, elapsed_milliseconds: float, *, verb: str | None = None,
               status: str | None = None, reason: str | None = None) -> None:
        row: dict[str, object] = {"time": round(now, 3), "event": event, "run": self._run,
                                  "turn": self._turn, "step": self._step,
                                  "elapsed_ms": elapsed_milliseconds}
        if verb in VERBS:
            row["verb"] = verb
        if status in STATUSES:
            row["status"] = status
        if reason in REASONS:
            row["reason"] = reason

        append_jsonl(self._output_path, row)

    def plan(self, turn: int, *, planning: bool = True) -> None:
        """Record the planner turn about to start, emitting only for a real planner call."""
        if not self._enabled:
            return

        self._turn, self._step = turn, 0
        if not planning:
            return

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


def record_chain_rejection(trace: DebugTrace, report: Report) -> None:
    """Record the stale action chain follow-up just dropped, when it names a known verb."""
    if not report.actions:
        return

    last = report.actions[-1]
    reason = last.get("stale_reason")
    if reason not in ("chain", "chain_target"):
        return

    line = str(last.get("line", ""))
    verb = line.split(maxsplit=1)[0] if line else ""
    if verb in VERBS:
        trace.rejected(verb, STALE, reason)


def trace_for(log_path: str, *, clock: Callable[[], float] = time.time,
              monotonic: Callable[[], float] = time.perf_counter) -> DebugTrace:
    """Return a debug trace for the session log, opted in only by a fresh private marker."""
    trace = DebugTrace(log_path, clock, monotonic)
    trace._begin(clock())

    return trace
