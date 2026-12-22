from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.progress.cycles import UNDONE_CLICKS
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from tests.support.longtask_fakes import BoardSession, Planner

FAR = "press #1 500 60"
NEAR = ["press #1 250 60", "press #1 270 80", "press #1 250 90", "press #1 270 80", "press #1 300 100"]


class NotedPlanner(Planner):
    def __init__(self, replies: list[str]) -> None:
        super().__init__(replies)
        self.notes: list[list[str]] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        self.notes.append(list(notes or ()))
        yield from super().plan(lang, transcript, snap, history)


class DrawnWindow(BoardSession):
    """A drawn window where any click on a piece only chooses it or leaves it out."""

    def _read_front(self, heard: object) -> Snapshot:
        return drawn(len(self.ex.ran) % 2)


def drawn(state: int) -> Snapshot:
    surface = Element(1, "AXImage", "canvas", "the whole window", frame=[0.0, 0.0, 800.0, 600.0], handle="canvas")

    return Snapshot(app={"name": "Editor", "bundle_id": "org.example.editor", "pid": 3}, window="Editor",
                    elements=[surface], texts=[f"{state} chosen"])


def told_after(lines: list[str], states: list[int]) -> list[str]:
    progress = Progress(Report("en", ""), [], None)
    progress.observe(drawn(0))
    for line, state in zip(lines, states, strict=True):
        progress.applied(parse_line(line), drawn(0))
        progress.observe(drawn(state))

    return progress.planning()


def test_the_planner_is_told_that_its_clicks_near_one_point_only_undo_each_other() -> None:
    planner = NotedPlanner([*NEAR[:4], "done"])
    DrawnWindow(planner, rounds=8).handle("speed the first piece up", "en")

    told = [[note for note in notes if note.startswith("Your last")] for notes in planner.notes]

    assert told == [[], [], [], [UNDONE_CLICKS.format(count=3)], [UNDONE_CLICKS.format(count=4)]]


@pytest.mark.parametrize(("lines", "states"), [
    (NEAR[:2], [1, 0]),
    (NEAR[:4], [1, 2, 3, 4]),
    (NEAR[:4], [1, 0, 1, 1]),
    ([NEAR[0], FAR, NEAR[0], FAR], [1, 0, 1, 0]),
    ([NEAR[0], NEAR[1], "key tab", NEAR[1]], [1, 0, 1, 0]),
])
def test_clicks_that_do_not_go_round_at_one_place_are_not_remarked_on(lines: list[str], states: list[int]) -> None:
    assert told_after(lines, states) == []
