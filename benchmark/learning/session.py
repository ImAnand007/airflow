from __future__ import annotations

from collections.abc import Callable

from benchmark.learning.desk import Clock, Desk
from benchmark.learning.planner import ScriptedPlanner
from benchmark.learning.schema import Asked, Measure
from runtime.incremental.adapter import NativeOcrCache
from runtime.session import Session
from runtime.session_types import FrontContext, Report
from runtime.snapshot import Snapshot


class DeskSession(Session):
    def __init__(self, desk: Desk, planner: ScriptedPlanner) -> None:
        """Run the real loop over a desk, on its clock, and keep what it would learn later for the caller."""
        super().__init__(planner, desk, desk, log=lambda *_: None, watch_factory=lambda: None)
        self.desk, self.monotonic = desk, desk.clock.now
        self.postponed: list[Callable[[], None]] = []
        self.learn_later = self.postponed.append

    def _read_front(self, heard: object) -> Snapshot:
        return self.desk.screen()

    def _window_only(self) -> Snapshot:
        return self.desk.screen()

    def _front_url(self) -> str | None:
        return None

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _augment_vision(self, snapshot: Snapshot, incremental: NativeOcrCache) -> int:
        return 0

    def _write(self, rep: Report) -> None:
        """Keep the report in memory only."""


def measure(asked: Asked, turn_seconds: float) -> Measure:
    """Carry out one request on a new desk, then let it be learned."""
    desk = Desk(asked.route.apps, Clock())
    planner = ScriptedPlanner(desk, asked, turn_seconds)
    session = DeskSession(desk, planner)

    report = session.handle(asked.request, asked.lang)
    seconds = desk.clock.now()
    for work in session.postponed:
        work()

    left = sorted(f"{app}: {done}" for app, done in desk.state.left)
    is_done = report.finished and not report.error and left == sorted(asked.leaves)
    return Measure(is_done, len(planner.turns), len(desk.taken), round(seconds, 2), len(planner.namings))
