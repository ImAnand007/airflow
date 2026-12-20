from __future__ import annotations

import threading
import time

from runtime.realtime.task import DelegatedTask, TaskOutcome, TaskState, outcome_of
from runtime.session_types import Report
from runtime.stopflag import StopFlag


def finished(detail: str = "") -> TaskOutcome:
    return TaskOutcome(TaskState.DONE, detail)


def test_a_finished_task_reports_its_result() -> None:
    task = DelegatedTask(lambda text: finished("the table is booked"), StopFlag())

    started = task.start("book a table")

    assert started == "working"
    assert task.wait(2.0)
    assert task.status() == "done: the table is booked"


def test_a_task_that_raises_is_reported_failed_with_its_reason() -> None:
    def run(text: str) -> TaskOutcome:
        raise ValueError("the page never loaded")

    task = DelegatedTask(run, StopFlag())

    task.start("book a table")

    assert task.wait(2.0)
    assert task.status() == "failed: ValueError: the page never loaded"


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


def test_stopping_a_task_sets_the_stop_flag_and_reports_stopped() -> None:
    stop = StopFlag()

    def run(text: str) -> TaskOutcome:
        while not stop.is_set():
            time.sleep(0.001)
        return TaskOutcome(TaskState.STOPPED)

    task = DelegatedTask(run, stop)

    task.start("book a table")

    assert task.stop() == "stopped"
    assert stop.is_set()
    assert task.wait(2.0)
    assert task.status() == "stopped"


def test_stopping_a_task_that_finished_does_not_set_the_stop_flag() -> None:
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


def test_a_failed_report_keeps_its_reason() -> None:
    report = Report(lang="en", transcript="book a table", error="the page never loaded")

    assert outcome_of(report) == TaskOutcome(TaskState.FAILED, "the page never loaded")


def test_a_finished_report_keeps_its_answer() -> None:
    report = Report(lang="en", transcript="book a table", answer="the table is booked")

    assert outcome_of(report) == TaskOutcome(TaskState.DONE, "the table is booked")
