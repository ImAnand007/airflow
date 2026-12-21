from __future__ import annotations

from runtime.guide import gate
from runtime.longtask import AutomaticTurns
from runtime.realtime.build import _task_runner
from runtime.session_types import Report
from tests.realtime.test_build_guide import FakeParts
from tests.support.live_fakes import FakeExecutor
from tests.support.longtask_fakes import BoardSession, Planner


class TaskPlanner:
    def handle(self, text: str, lang: str, *, max_rounds: AutomaticTurns | None = None) -> Report:
        finished = isinstance(max_rounds, AutomaticTurns) and max_rounds.initial == 16

        return Report(lang=lang, transcript=text, finished=finished)


def test_delegated_task_receives_the_automatic_task_turn_allowance() -> None:
    parts = FakeParts(gate.wrap(FakeExecutor()), cloud=TaskPlanner())
    task = _task_runner(parts)

    task.start("work")

    assert task.wait(2.0)
    assert task.status() == "done"


def test_delegated_task_can_progress_beyond_the_initial_allowance() -> None:
    session = BoardSession(Planner(["press #1"] * 20 + ["done"]))
    parts = FakeParts(gate.wrap(session.ex), cloud=session)
    task = _task_runner(parts)

    task.start("Control")

    assert task.wait(2.0)
    assert task.status() == "done"
    assert len(session.ex.ran) == 20


def test_delegated_task_keeps_the_session_cost_ceiling() -> None:
    session = BoardSession(Planner(["press #1"] * 20, cost=0.2))
    parts = FakeParts(gate.wrap(session.ex), cloud=session)
    task = _task_runner(parts)

    task.start("Control")

    assert task.wait(2.0)
    assert task.status().startswith("failed:")
    assert len(session.brain.turns) == 3
