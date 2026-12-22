from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from .. import longtask
from .. import target
from ..fast import config
from ..ownplanner import DEFAULT_TASK_ROUNDS
from ..recall.access import untrusted
from ..session_types import Report
from ..stopflag import StopFlag
from . import settings
from .messages import task_message

if TYPE_CHECKING:
    from ..session import Session

TASK_JOIN_TIMEOUT_IN_SECONDS = 0.25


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
    def is_running(self) -> bool:
        """Whether the worker is still alive."""

    def consume_screen_change(self) -> bool:
        """Consume the worker's notification that screen references are stale."""

    def start(self, text: str) -> str:
        """Begin one task, or report the one already running."""

    def status(self) -> str:
        """How the task is going: working, done with its result, failed, or stopped."""

    def stop(self) -> str:
        """Ask the task to stop and report it stopped."""

    def cancel(self) -> None:
        """Cancel the running worker and wait for it to finish."""

    def held_stop_revision(self) -> int | None:
        """The stop left set for a worker that is still winding down, or None when a newer one took over."""


class DelegatedTask:
    def __init__(self, run: Callable[[str], TaskOutcome], executor_stop: StopFlag, language: str = "en") -> None:
        self._run = run
        self._executor_stop = executor_stop
        self._language = language
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._outcome = TaskOutcome(TaskState.DONE)
        self._stopping = threading.Event()
        self._screen_changed = False
        self._held_stop_revision: int | None = None
        self._last_stop_revision: int | None = None

    def start(self, text: str) -> str:
        """Begin one task on its own thread, or report the one already running."""
        with self._lock:
            if self._is_running():
                return _describe(self._outcome)
            self._outcome = TaskOutcome(TaskState.WORKING)
            self._stopping.clear()
            self._thread = threading.Thread(target=self._work, args=(text,), name="freefall-task", daemon=True)
            self._thread.start()
            return _describe(self._outcome)

    def status(self) -> str:
        """How the task is going: working, done with its result, failed, or stopped."""
        with self._lock:
            return _describe(self._outcome)

    def is_running(self) -> bool:
        """Whether the worker is still alive."""
        with self._lock:
            return self._is_running()

    def consume_screen_change(self) -> bool:
        """Consume the worker's notification that screen references are stale."""
        with self._lock:
            changed = self._screen_changed
            self._screen_changed = False
            return changed

    def stop(self) -> str:
        """Ask the running task to stop, and report it stopped.

        The executor's flag also stops the cloud session's action loop.
        """
        with self._lock:
            if not self._is_running():
                return settings.result("stopped")
            self._stopping.set()
            self._outcome = TaskOutcome(TaskState.STOPPED)

        revision = self._executor_stop.revision()
        was_stopped = self._executor_stop.is_set()
        owns_stop = not was_stopped and self._executor_stop.set_if_current(revision)
        if owns_stop:
            self._held_stop_revision = self._last_stop_revision = revision + 1
        if self.wait(TASK_JOIN_TIMEOUT_IN_SECONDS) and owns_stop:
            self._release_stop()
        return settings.result("stopped")

    def held_stop_revision(self) -> int | None:
        """The stop left set for a worker that is still winding down, or None when a newer one took over."""
        held = self._held_stop_revision
        return held if held == self._executor_stop.revision() else None

    def has_set_stop(self, revision: int) -> bool:
        """Whether this stop is the last one the task set to end its own work, and not a stop key."""
        return self._last_stop_revision == revision

    def cancel(self) -> None:
        """Cancel the running worker and wait for it to finish.

        Used when the conversation ends: close, failure, or microphone loss.
        Signals an active worker and joins it.
        """
        self.stop()
        self.wait()
        self._release_stop()

    def should_stop(self) -> bool:
        """Whether the task has been asked to stop."""
        return self._stopping.is_set()

    def wait(self, timeout_in_seconds: float | None = None) -> bool:
        """Block until the running task has finished, at most the timeout; True when it has."""
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout_in_seconds)
        return not thread.is_alive()

    def _release_stop(self) -> None:
        held, self._held_stop_revision = self._held_stop_revision, None
        if held is not None:
            self._executor_stop.clear_if_current(held)

    def _is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _work(self, text: str) -> None:
        try:
            with untrusted():
                outcome = TaskOutcome(TaskState.STOPPED) if self._stopping.is_set() else self._run(text)
        except Exception:  # noqa: BLE001  a task that blows up is reported, not raised
            outcome = TaskOutcome(TaskState.FAILED, task_message(self._language, "failed"))

        with self._lock:
            self._outcome = TaskOutcome(TaskState.STOPPED) if self._stopping.is_set() else outcome
            self._screen_changed = True


def _describe(outcome: TaskOutcome) -> str:
    if outcome.state == TaskState.WORKING:
        return settings.result("working")
    if outcome.state == TaskState.STOPPED:
        return settings.result("stopped")
    if outcome.state == TaskState.FAILED:
        return settings.with_detail("failed", outcome.detail)
    return settings.with_detail("done", outcome.detail)


def outcome_of(report: Report) -> TaskOutcome:
    """The status of a finished plan: stopped, its answer, or why it failed."""
    if report.stopped:
        return TaskOutcome(TaskState.STOPPED)
    if report.refused:
        return TaskOutcome(TaskState.FAILED, task_message(report.lang, "refused"))
    if report.is_unanswered:
        return TaskOutcome(TaskState.FAILED, report.error)
    if report.error:
        return TaskOutcome(TaskState.FAILED, task_message(report.lang, "incomplete"))
    if not report.finished:
        return TaskOutcome(TaskState.FAILED, task_message(report.lang, "incomplete"))
    return TaskOutcome(TaskState.DONE)


def run_as_task(session: Session, text: str, language: str) -> TaskOutcome:
    """Run a delegated request with the command loop's adaptive task allowance."""
    turns = longtask.AutomaticTurns(int(config().get("task_rounds", DEFAULT_TASK_ROUNDS)))
    try:
        with untrusted():
            return outcome_of(session.handle(text, language, max_rounds=turns))
    finally:
        target.clear()
