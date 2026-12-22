from __future__ import annotations

from collections.abc import Callable, Sequence

from runtime.actions import Action
from runtime.judge.schema import Answer, Evidence, Question
from runtime.realtime.agent import LiveAgent, LiveDeps
from runtime.realtime.fake import FakeAudioOut, FakeBackend
from runtime.realtime.resolver import Resolver
from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from runtime.stopflag import StopFlag


def screen() -> Snapshot:
    """A small fake screen: a search field, two result links and a button."""
    return Snapshot(app={"name": "Fake", "pid": 1}, elements=[
        Element(id=1, role="AXSearchField", kind="searchfield", label="Search"),
        Element(id=2, role="AXLink", kind="link", label="Result one"),
        Element(id=3, role="AXLink", kind="link", label="Result two"),
        Element(id=4, role="AXButton", kind="button", label="Go"),
    ])


class RecordingExecutor:
    """The injected run: it records the actions and can act while one is running."""

    def __init__(self, status: str = DONE) -> None:
        self.actions: list[Action] = []
        self.status = status
        self.on_run: Callable[[], None] | None = None

    def run(self, action: Action) -> Result:
        self.actions.append(action)
        if self.on_run is not None:
            self.on_run()
        return Result(self.status, action.line())


class RecordingJudge:
    name = "recording"

    def __init__(self, probability: float = 0.9) -> None:
        self.probability = probability
        self.asked: list[Question] = []

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        self.asked.extend(questions)
        return [Answer(name=question.name, probability=self.probability) for question in questions]


class FakeTaskRunner:
    """The long task as the conversation drives it, recording what it was asked."""

    def __init__(self) -> None:
        self.started: list[str] = []
        self.stopped = 0
        self.cancelled = False
        self.reply = "done: the table is booked"

    def start(self, text: str) -> str:
        self.started.append(text)
        return "working"

    def is_running(self) -> bool:
        return False

    def consume_screen_change(self) -> bool:
        return False

    def status(self) -> str:
        return self.reply

    def stop(self) -> str:
        self.stopped += 1
        return "stopped"

    def cancel(self) -> None:
        self.cancelled = True

    def held_stop_revision(self) -> int | None:
        return None


class Scene:
    def __init__(self, events: Sequence = (), status: str = DONE) -> None:
        self.backend = FakeBackend(events)
        self.audio = FakeAudioOut()
        self.stop = StopFlag()
        self.executor = RecordingExecutor(status)
        self.judge = RecordingJudge()
        self.shown: list[str] = []
        self.marked: list[list[str]] = []
        self.task = FakeTaskRunner()
        self.guided = False
        self.pictures: list[bytes] = []
        self.captures = 0
        self.reads = 0

    def read_screen(self) -> Snapshot:
        self.reads += 1
        return screen()

    def take_picture(self) -> bytes | None:
        self.captures += 1
        return self.pictures.pop(0) if self.pictures else b"picture"

    def deps(self) -> LiveDeps:
        return LiveDeps(read_screen=self.read_screen, take_picture=self.take_picture,
                        run=self.executor.run, judge=self.judge, show=self.shown.append,
                        mark=self.marked.append, task=self.task, is_guided=lambda: self.guided,
                        audio_out=self.audio, stop_flag=self.stop)

    def agent(self, resolver: Resolver | None = None) -> LiveAgent:
        return LiveAgent(self.backend, self.deps(), resolver=resolver)
