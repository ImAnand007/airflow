from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

from .test_longtask import BoardSession, Planner


class Renumbered(BoardSession):
    period = 1
    native = True

    def _read_front(self, heard: object) -> Snapshot:
        step = len(self.ex.ran)
        page = step % self.period if self.period else step
        elements = [
            Element(2 * step + index, "AXButton", "button", "Item", frame=[index * 40, 0, 30, 30],
                    handle=[index] if self.native else None, seen=not self.native)
            for index in (1, 2)
        ]
        return Snapshot({"pid": 9}, elements=elements, texts=[f"Page {page}"])


@pytest.mark.parametrize("pattern", ["press #{a}", "drag #{a} #{b}", "press #{a} 7 8", "scroll #{a}"])
@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("period", [1, 2, 5, 0])
def test_loop_detection_survives_new_ids_for_the_same_targets(pattern: str, native: bool, period: int) -> None:
    lines = [pattern.format(a=2 * step + 1, b=2 * step + 2) for step in range(20)]
    session = Renumbered(Planner([*lines, "done"]), rounds=24)
    session.period, session.native = period, native

    result = session.handle("Atlas", "en")

    if not period:
        assert result.finished and not result.error
        assert session.ex.ran == lines
        return

    assert result.error == STUCK and not result.finished
    assert session.ex.ran == lines[:3 * period]
    assert result.repeated == session.ex.ran[-1]


@pytest.mark.parametrize("native", [True, False])
def test_a_reused_id_does_not_join_distinct_drag_destinations(native: bool) -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    action = parse_line("drag #1 #2")
    for offset in range(6):
        source = Element(1, "AXButton", "button", "Item", handle="origin")
        destination = Element(2, "AXButton", "button", "Item", frame=[offset * 40, 0, 30, 30],
                              handle=offset if native else None, seen=not native)
        snapshot = Snapshot({"pid": 9}, elements=[source, destination], texts=["Stable"])
        assert progress.observe(snapshot)
        progress.applied(action, snapshot)

    assert not progress.report.error


def test_different_points_in_one_surface_are_different_actions() -> None:
    progress = Progress(Report("en", "Atlas"), [], None)
    surface = Element(1, "AXGroup", "surface", "Board", handle=9)
    snapshot = Snapshot({"pid": 9}, elements=[surface], texts=["Stable"])
    for offset in range(6):
        assert progress.observe(snapshot)
        progress.applied(parse_line(f"press #1 {offset} 5"), snapshot)

    assert not progress.report.error
