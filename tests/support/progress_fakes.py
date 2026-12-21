from __future__ import annotations

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Report, Session


class RecordingPlanner:
    cloud = True

    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)
        self.histories: list[list[str]] = []
        self.last = Call()

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str]) -> list[Action]:
        self.histories.append(history.copy())
        self.last = Call(provider="fake", model="fake")
        return parse(next(self.replies, "done"))


class Recorder:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.lines: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.lines.append(action.line())
        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        return None


class Replay(Session):
    def __init__(self, screens: list[list[str]], replies: list[str]) -> None:
        self.screens = screens
        self.reader = self.ex = Recorder()
        self.brain = RecordingPlanner(replies)
        self.max_rounds = 12
        self.settle_s = self.generation = 0
        self.watches = None

    def log(self, message: str) -> None:
        return None

    def _read_front(self, heard: object) -> Snapshot:
        texts = self.screens[min(len(self.ex.lines), len(self.screens) - 1)]
        elements = [Element(index, "AXButton", "button", str(index), handle=index) for index in range(1, 20)]
        elements.append(Element(20, "AXGroup", "group", "Board", focused=True, handle="board"))
        return Snapshot(app={"bundle_id": "test", "pid": 1}, texts=texts, elements=elements, binding=Binding("game"))

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report: Report) -> None:
        return None
