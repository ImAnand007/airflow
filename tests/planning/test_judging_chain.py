from __future__ import annotations

from dataclasses import replace

from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.judging.desk import Desk
from tests.planning.test_judging_completion import Judge, judging_for
from tests.planning.test_longtask import BoardSession, Planner

SURFACE = Element(1, "AXImage", "canvas", "drawing surface 600 wide 400 high", handle="surface",
                  frame=[0.0, 100.0, 600.0, 400.0], in_web=True)
FIELD = Element(2, "AXTextField", "textfield", "Search", handle="field")


def drawing() -> Snapshot:
    return Snapshot(app={"name": "Board", "bundle_id": "test.board", "pid": 3}, window="Board",
                    elements=[SURFACE, FIELD], binding=Binding("board"))


class DrawingSession(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))

    def _read_front(self, heard: object) -> Snapshot:
        return drawing()

    def _window_only(self) -> Snapshot:
        return drawing()

    def _write(self, report) -> None:
        self.judging.record(report)


def six_strokes() -> str:
    return "\n".join(f"drag #1 {20 * stroke} 120 {20 * stroke + 60} 240" for stroke in range(1, 7))


def test_six_strokes_on_one_surface_run_in_one_round() -> None:
    planner = Planner([f"{six_strokes()}\ndone"])
    judge = Judge({"task_done": 0.9})
    session = DrawingSession(planner, judge)

    report = session.handle("draw a house", "en")

    assert report.finished and len(planner.turns) == 1
    assert len(session.ex.ran) == 6 and session.ex.ran[0] == "drag #1 20 120 80 240"


class SheetSession(BoardSession):
    def __init__(self, brain: Planner, judge: Judge, rounds: int = 3) -> None:
        super().__init__(brain, rounds)
        self._judging = Desk(brain, judging_for(judge))

    def _read_front(self, heard: object) -> Snapshot:
        if self.ex.ran:
            return replace(drawing(), dialog="sheet", scope="sheet")

        return drawing()

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _write(self, report) -> None:
        self.judging.record(report)


def test_a_line_without_an_element_runs_after_a_dialog_changed_the_screen() -> None:
    planner = Planner(["press #2\npaste", "done"])
    judge = Judge({"task_done": 0.9})
    session = SheetSession(planner, judge)

    session.handle("type in the field", "en")

    assert session.ex.ran == ["press #2", "paste"]
