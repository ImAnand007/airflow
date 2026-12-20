from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.guide import gate
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _task_runner
from runtime.realtime.task import DelegatedTask, TaskOutcome, outcome_of
from runtime.session_types import Report
from runtime.stopflag import StopFlag
from tests.realtime.scene import Scene
from tests.realtime.test_build_guide import FakeParts
from tests.realtime.test_task_safety import blocking_task, call
from tests.support.live_fakes import FakeExecutor


@pytest.mark.parametrize("language,expected", [
    ("en", "the planner did not complete the task"),
    ("es", "el planificador no terminó la tarea"),
])
def test_incomplete_report_uses_the_conversation_language(language: str, expected: str) -> None:
    report = Report(lang=language, transcript="work", error="private detail")

    assert outcome_of(report).detail == expected


def test_task_exception_uses_the_conversation_language() -> None:
    def run(text: str) -> TaskOutcome:
        raise ValueError("private detail")

    task = DelegatedTask(run, StopFlag(), language="es")
    task.start("work")

    assert task.wait(1.0)
    assert task.status() == "failed: la tarea falló"


def test_refused_report_uses_the_conversation_language() -> None:
    report = Report(lang="es", transcript="work", refused=True)

    assert outcome_of(report).detail == "se rechazó una acción"


def test_language_without_task_messages_falls_back_to_english() -> None:
    report = Report(lang="fr", transcript="work", refused=True)

    assert outcome_of(report).detail == "an action was refused"


def test_missing_planner_uses_the_conversation_language() -> None:
    parts = FakeParts(gate.wrap(FakeExecutor()))
    parts.default_lang = "es"
    task = _task_runner(parts)
    task.start("work")

    assert task.wait(1.0)
    assert task.status() == "failed: esta tarea necesita un planificador"


def test_busy_refusal_uses_the_conversation_language() -> None:
    scene = Scene([call("act", {"lines": ["press #1"]}, "act")])
    task, entered, release = blocking_task(scene.stop)
    task.start("work")
    assert entered.wait(1.0)
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task), language="es")

    try:
        agent.step(0.0)
        assert scene.backend.answers == [("act", "failed: hay una tarea en curso; detenela o esperá")]
    finally:
        release.set()
        assert task.wait(1.0)
