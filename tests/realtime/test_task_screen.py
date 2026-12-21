from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from runtime.judge.schema import Answer, Evidence, Question
from runtime.realtime.agent import LiveAgent
from runtime.snapshot import Element, Snapshot
from tests.realtime.scene import RecordingJudge, Scene
from tests.realtime.test_task_safety import blocking_task, call


class EvidenceJudge(RecordingJudge):
    def __init__(self) -> None:
        super().__init__()
        self.evidence = ""

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        self.evidence = evidence.text
        return super().decide(questions, evidence, timeout_in_seconds)


def test_find_and_check_read_fresh_screen_during_a_task() -> None:
    scene = Scene([call("find", {"target": "search field"}, "before")])
    task, entered, release = blocking_task(scene.stop)
    current = [scene.read_screen()]
    judge = EvidenceJudge()
    agent = LiveAgent(scene.backend, replace(scene.deps(), task=task,
                                            read_screen=lambda: current[0], judge=judge))
    agent.step(0.0)
    task.start("work")
    assert entered.wait(1.0)
    current[0] = Snapshot(app={"name": "Fake", "pid": 1}, elements=[
        Element(id=9, role="AXButton", kind="button", label="New control"),
    ])
    scene.backend.queue([call("find", {"target": "New control"}, "find"),
                         call("check", {"question": "Is the new control present?"}, "check")])

    try:
        agent.step(0.0)
        assert scene.backend.answers[-2:] == [("find", "t2"), ("check", "yes")]
        assert "New control" in judge.evidence
        assert "Search" not in judge.evidence
    finally:
        release.set()
        assert task.wait(1.0)
