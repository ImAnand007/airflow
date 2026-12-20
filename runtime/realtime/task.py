from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from ..session_types import Report
from ..stopflag import StopFlag
from . import settings


class TaskState(StrEnum):
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


@dataclass(frozen=True)
class TaskOutcome:
    state: TaskState
    detail: str = ""


@runtime_checkable
class TaskRunner(Protocol):
    """The long task as the conversation drives it."""

    def start(self, text: str) -> str:
        """Begin one task, or report the one already running."""

    def status(self) -> str:
        """How the task is going: working, done with its result, failed, or stopped."""

    def stop(self) -> str:
        """Ask the task to stop and report it stopped."""


class DelegatedTask:
    def __init__(self, run: Callable[[str], TaskOutcome], stop_flag: StopFlag) -> None:
        self._run = run
        self._stop_flag = stop_flag
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._outcome = TaskOutcome(TaskState.DONE)
        self._is_stopping = False

    def start(self, text: str) -> str:
        """Begin one task on its own thread, or report the one already running."""
        with self._lock:
            if self._is_running():
                return _describe(self._outcome)
            self._outcome = TaskOutcome(TaskState.WORKING)
            self._is_stopping = False
            self._thread = threading.Thread(target=self._work, args=(text,), name="freefall-task", daemon=True)
            self._thread.start()
            return _describe(self._outcome)

    def status(self) -> str:
        """How the task is going: working, done with its result, failed, or stopped."""
        with self._lock:
            return _describe(self._outcome)

    def stop(self) -> str:
        """Ask the running task to stop, and report it stopped."""
        with self._lock:
            running = self._is_running()
            if running:
                self._is_stopping = True
                self._outcome = TaskOutcome(TaskState.STOPPED)
        if running:
            self._stop_flag.set()
        return settings.result("stopped")

    def wait(self, timeout_in_seconds: float | None = None) -> bool:
        """Block until the running task has finished, at most the timeout; True when it has."""
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout_in_seconds)
        return not thread.is_alive()

    def _is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _work(self, text: str) -> None:
        try:
            outcome = self._run(text)
        except Exception as error:  # noqa: BLE001  a task that blows up is reported, not raised
            outcome = TaskOutcome(TaskState.FAILED, f"{type(error).__name__}: {error}")
        with self._lock:
            self._outcome = TaskOutcome(TaskState.STOPPED) if self._is_stopping else outcome


def _describe(outcome: TaskOutcome) -> str:
    if outcome.state == TaskState.WORKING:
        return settings.result("working")
    if outcome.state == TaskState.STOPPED:
        return settings.result("stopped")
    if outcome.state == TaskState.FAILED:
        return _with_detail(settings.result("failed"), outcome.detail)
    return _with_detail(settings.result("done"), outcome.detail)


def _with_detail(label: str, detail: str) -> str:
    return f"{label}: {detail}" if detail else label


def outcome_of(report: Report) -> TaskOutcome:
    """The status of a finished plan: stopped, its answer, or why it failed."""
    if report.stopped:
        return TaskOutcome(TaskState.STOPPED)
    if report.error:
        return TaskOutcome(TaskState.FAILED, report.error)
    return TaskOutcome(TaskState.DONE, report.answer or report.note)
