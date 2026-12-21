from __future__ import annotations

import threading
import time

from runtime import target as command_target
from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState, outcome_of, run_as_task
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.actions.test_target_real_host import wrapped


def finished(detail: str = "") -> TaskOutcome:
    return TaskOutcome(TaskState.DONE, detail)


def test_a_finished_task_reports_its_result() -> None:
    task = DelegatedTask(lambda text: finished("the table is booked"), StopFlag())

    started = task.start("book a table")

    assert started == "working"
    assert task.wait(2.0)
    assert task.status() == "done: the table is booked"


def test_a_task_that_raises_is_reported_with_a_fixed_failure_category() -> None:
    def run(text: str) -> TaskOutcome:
        raise ValueError("the page never loaded")

    task = DelegatedTask(run, StopFlag())

    task.start("book a table")

    assert task.wait(2.0)
    assert task.status() == "failed: the task failed"


def test_only_one_task_runs_at_a_time() -> None:
    release = threading.Event()
    started: list[str] = []

    def run(text: str) -> TaskOutcome:
        started.append(text)
        release.wait(2.0)
        return finished("ok")

    task = DelegatedTask(run, StopFlag())

    assert task.start("first") == "working"
    assert task.start("second") == "working"
    release.set()

    assert task.wait(2.0)
    assert started == ["first"]


def test_a_new_task_runs_once_the_previous_one_finished() -> None:
    task = DelegatedTask(lambda text: finished(text), StopFlag())

    task.start("first")
    assert task.wait(2.0)
    task.start("second")

    assert task.wait(2.0)
    assert task.status() == "done: second"


def test_stopping_a_task_signals_the_executor_and_reports_stopped() -> None:
    stop = StopFlag()

    def run(text: str) -> TaskOutcome:
        while not stop.is_set():
            time.sleep(0.001)
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, stop)

    task.start("book a table")

    assert task.stop() == "stopped"
    assert stop.revision() == 1
    assert not stop.is_set()
    assert task.wait(2.0)
    assert task.status() == "stopped"


def test_stopping_a_finished_task_does_not_set_the_executor_flag() -> None:
    stop = StopFlag()
    task = DelegatedTask(lambda text: finished("ok"), stop)
    task.start("book a table")
    assert task.wait(2.0)

    task.stop()

    assert not stop.is_set()


def test_status_before_any_task_reports_nothing_is_running() -> None:
    task = DelegatedTask(lambda text: finished("ok"), StopFlag())

    assert task.status() == "done"


def test_a_stopped_report_is_a_stopped_outcome() -> None:
    report = Report(lang="en", transcript="book a table", stopped=True)

    assert outcome_of(report) == TaskOutcome(TaskState.STOPPED)


def test_a_failed_report_uses_a_fixed_failure_category() -> None:
    report = Report(lang="en", transcript="book a table", error="the page never loaded")

    assert outcome_of(report) == TaskOutcome(TaskState.FAILED, "the planner did not complete the task")


def test_a_finished_report_without_provenance_withholds_its_answer() -> None:
    report = Report(lang="en", transcript="book a table", answer="the table is booked", finished=True)

    assert outcome_of(report) == TaskOutcome(TaskState.DONE)


def test_a_refused_report_is_failed_not_done() -> None:
    report = Report(lang="en", transcript="book a table", refused=True)

    outcome = outcome_of(report)

    assert outcome.state == TaskState.FAILED


def test_an_unfinished_report_is_failed_not_done() -> None:
    report = Report(lang="en", transcript="book a table", finished=False)

    outcome = outcome_of(report)

    assert outcome.state == TaskState.FAILED


def test_a_refused_report_uses_a_fixed_failure_category() -> None:
    report = Report(lang="en", transcript="book a table", refused=True, note="the user said no",
                    answer="the table is booked")

    outcome = outcome_of(report)

    assert outcome.state == TaskState.FAILED
    assert outcome.detail == "an action was refused"


def test_task_stop_does_not_set_a_separate_shared_flag() -> None:
    """Stop uses the executor flag passed at construction, not the conversation's."""
    executor_stop = StopFlag()
    conversation_stop = StopFlag()

    def run(text: str) -> TaskOutcome:
        while not executor_stop.is_set():
            time.sleep(0.001)
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, executor_stop)
    task.start("work")

    task.stop()

    assert executor_stop.revision() == 1
    assert not executor_stop.is_set()
    assert not conversation_stop.is_set()


def test_exception_messages_are_sanitized_to_one_line() -> None:
    """Messages forwarded to the conversation provider must not leak raw data."""
    def run(text: str) -> TaskOutcome:
        raise RuntimeError("secret token: abc123\nrequest body: {password: s3cret}\nmore data")

    task = DelegatedTask(run, StopFlag())
    task.start("do something")

    assert task.wait(2.0)
    status = task.status()

    assert status.startswith("failed:")
    assert "\n" not in status


def test_exception_messages_are_truncated() -> None:
    """Very long exception messages are truncated to a safe length."""
    def run(text: str) -> TaskOutcome:
        raise ValueError("x" * 500)

    task = DelegatedTask(run, StopFlag())
    task.start("do something")

    assert task.wait(2.0)
    status = task.status()

    assert status.startswith("failed:")
    assert len(status) < 500


def test_a_worker_can_be_cancelled_and_joined() -> None:
    """After the conversation ends, cancel signals the worker and joins it."""
    entrance = threading.Event()
    release = threading.Event()

    def run(text: str) -> TaskOutcome:
        entrance.set()
        assert release.wait(2.0)
        return finished("ok")

    task = DelegatedTask(run, StopFlag())
    task.start("run this")
    assert entrance.wait(2.0)

    release.set()
    task.cancel()

    assert task.wait(2.0)


def test_cancel_stops_and_joins_an_idle_task() -> None:
    """Cancel on a task that never ran must not block."""
    task = DelegatedTask(lambda text: finished("ok"), StopFlag())

    task.cancel()

    assert task.wait(2.0)


def test_cancelling_an_idle_task_does_not_mark_it_stopped() -> None:
    task = DelegatedTask(lambda text: finished("ok"), StopFlag())

    assert not task.should_stop()

    task.cancel()

    assert not task.should_stop()


def test_outcome_of_a_refused_report_does_not_expose_its_answer() -> None:
    report = Report(lang="en", transcript="book a table", refused=True, answer="the table is booked")

    outcome = outcome_of(report)

    assert outcome.state == TaskState.FAILED
    assert outcome.detail == "an action was refused"


def test_a_delegated_task_releases_the_target_when_it_ends() -> None:
    reader = wrapped({"app41": {"AXFocusedWindow": "win"}, "win": {"AXRole": "AXWindow", "AXWindowNumber": 77}})

    class Session:
        def handle(self, text: str, language: str, max_rounds=None) -> Report:
            command_target.pin_window(reader)
            assert command_target.current() is not None
            return Report(lang=language, transcript=text, finished=True)

    try:
        outcome = run_as_task(Session(), "open it", "en")

        assert outcome.state == TaskState.DONE
        assert command_target.current() is None
    finally:
        command_target.clear()
