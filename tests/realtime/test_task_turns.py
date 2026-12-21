from __future__ import annotations

from runtime.guide import gate
from runtime.longtask import AutomaticTurns
from runtime.realtime.build import _task_runner
from runtime.session_types import Report
from tests.realtime.test_build_guide import FakeParts
from tests.support.live_fakes import FakeExecutor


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
