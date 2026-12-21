from __future__ import annotations

from runtime.actions import parse
from runtime.axtree import Snapshot
from runtime.closing import Closing
from runtime.historyprivacy import PlannerHistory
from runtime.longtask import Budget
from runtime.planner import BrainError, Call
from runtime.revision import Revision
from runtime.safety import StopFlag
from runtime.session_types import Report


class Closed:
    cloud = True
    sees_content = True

    def __init__(self, reply: str = 'answer "closed."', cost: float = 0.25, ms: float = 42.0,
                 fails: bool = False) -> None:
        self.reply, self.cost, self.ms, self.fails = reply, cost, ms, fails
        self.turns: list[dict[str, object]] = []
        self.notes: list[str] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang, transcript, snap, history, notes=None):
        self.turns.append({"transcript": transcript, "history": list(history), "snap": snap})
        self.notes = list(notes or [])
        self.last = Call(provider="fake", model="fake", cost_usd=self.cost, ms_total=self.ms)
        if self.fails:
            raise BrainError("the stream failed")
        yield from parse(self.reply)


class Stopping(Closed):
    """A planner the user stops while it is writing the closing reply."""

    def __init__(self, stop: StopFlag) -> None:
        super().__init__()
        self.stop = stop

    def plan(self, lang, transcript, snap, history, notes=None):
        self.stop.set()
        yield from super().plan(lang, transcript, snap, history, notes)


def closing(brain: Closed, report: Report | None = None, projection: PlannerHistory | None = None,
            is_private: bool = False, snapshot: Snapshot | None = None, budget: Budget | None = None,
            stop: StopFlag | None = None, revision: Revision | None = None, ticket: object = None,
            account=None, private_history_before: int = 0, notes: list[str] | None = None) -> Closing:
    return Closing(brain=brain, report=report or Report(lang="en", transcript="do it", error="boom"),
                   projection=projection or PlannerHistory([], controls=False), is_private=is_private,
                   snapshot=snapshot, budget=budget or Budget(4, 4, long=True), stop=stop or StopFlag(),
                   revision=revision, ticket=ticket, account=account or (lambda report: None),
                   private_history_before=private_history_before, notes=notes or [])
