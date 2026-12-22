from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from io import BytesIO

from PIL import Image

from runtime.actions import Action
from runtime.judging.desk import Desk
from runtime.longtask import AutomaticTurns, Budget
from runtime.look import Picture
from runtime.session import Report
from runtime.snapshot import Snapshot
from tests.planning.test_judging_completion import Judge, judging_for
from tests.support.longtask_fakes import BoardSession, Planner, Quiet, board

TURN_SECONDS = 1.5
CALL_COST = 0.01
Shown = Callable[[float, list[str]], str]
LINE_BREAK = " | "
LIMITS = {"wait_s": 1.0, "wait_ceiling_s": 16.0, "wait_budget_s": 8.0, "longest_s": 600, "most_usd": 0.5,
          "continue_on_progress": True, "watch_figures_s": 2.0}


def pictured(color: str) -> Picture:
    """A picture of a window that is all of one color."""
    encoded = BytesIO()
    Image.new("RGB", (160, 100), color).save(encoded, format="JPEG")

    return Picture(f"data:image/jpeg;base64,{base64.b64encode(encoded.getvalue()).decode()}", 1, 160, 100, 1.0)


class PassingTime(Quiet):
    """A reader whose waits take their time on a clock of its own."""

    def __init__(self) -> None:
        super().__init__()
        self.now = 0.0

    def pump(self, seconds: float) -> None:
        super().pump(seconds)
        self.now += seconds


class TimedPlanner(Planner):
    """A planner that takes its time to answer and remembers when it was asked."""

    def __init__(self, reply: Callable[[Snapshot, int], str], cost: float = CALL_COST) -> None:
        super().__init__([], cost)
        self.reply, self.asked_at, self.notes = reply, [], []
        self.time = PassingTime()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Answer with what the scripted planner says to this screen on this turn."""
        self.asked_at.append(self.time.now)
        self.notes.append(list(notes or []))
        self.time.now += TURN_SECONDS
        self.replies = [self.reply(snap, len(self.turns))]
        yield from super().plan(lang, transcript, snap, history, notes, picture, system)


class WatchedPage(BoardSession):
    """A page whose texts depend on the time that has passed and on what was done to it."""

    def __init__(self, planner: TimedPlanner, shown: Shown, probability_done: float = 1.0) -> None:
        super().__init__(planner)
        self.reader, self.shown = planner.time, shown
        self.monotonic = lambda: planner.time.now
        self.judge = Judge({"task_done": probability_done})
        self._judging = Desk(planner, judging_for(self.judge))

    def ask(self, request: str, lang: str = "en") -> Report:
        """Hand the request over as the live command does with a task."""
        return self.handle(request, lang, max_rounds=AutomaticTurns(16))

    def _budget(self, rounds: int) -> Budget:
        return Budget(rounds, self.max_pictures, limits=dict(LIMITS), clock=self.monotonic)

    def _write(self, report: Report) -> None:
        self.judging.record(report)

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = board()
        snapshot.texts = self.shown(self.reader.now, self.ex.ran).split(LINE_BREAK)

        return snapshot
