from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime.actions import Action, parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.longtask import AutomaticTurns
from runtime.planner import Call
from runtime.progress.misses import KEPT_BACK
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from tests.planning.test_roundtrip import PRESS, WAITED, follow, page, run
from tests.support.longtask_fakes import BoardSession

QUEUED = page("Go", texts=["Queued"])
GO = parse_line("press #1")
SHOWN = page("Go", "Go", "Go")


class Insisting:
    """A planner that presses the same button and waits, whatever it is told."""

    cloud = sees_content = True

    def __init__(self) -> None:
        self.told: list[list[str]] = []
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        self.told.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse("press #1\nwait")


class Counting(Insisting):
    """A planner that presses a button a few times, waits after each and then says that it is done."""

    def __init__(self, count: int) -> None:
        super().__init__()
        self.left = count

    def plan(self, *given: object, **named: object) -> Iterator[Action]:
        self.last, self.left = Call(provider="fake", model="fake"), self.left - 1
        yield from parse("press #1\nwait" if self.left >= 0 else "done")


class ExportPanel(BoardSession):
    def _read_front(self, heard: object) -> Snapshot:
        elements = [Element(index, "AXButton", "button", name, frame=[90.0 * index, 90.0, 80.0, 30.0], handle=name)
                    for index, name in enumerate(("Open folder", "Close"), start=1)]

        return Snapshot({"name": "Cutter", "bundle_id": "org.example.cutter", "pid": 3}, "Export", elements, ["Exported"])


def test_a_button_that_does_nothing_is_pressed_twice_and_no_more_although_each_press_is_waited_for() -> None:
    session = ExportPanel(Insisting())
    session.ex.confirmer, session.ex.review = "direct", SimpleNamespace(allows=lambda action, snapshot: True)

    report = session.handle("export the video", "en", max_rounds=AutomaticTurns(30))

    assert session.ex.ran == ["press #1"] * 2
    assert session.brain.told[3][-1] == f"press #1{KEPT_BACK}"
    assert report.error == STUCK


def test_the_press_is_kept_back_without_ending_the_task_until_the_planner_insists() -> None:
    progress = follow([(PRESS, QUEUED), (WAITED, QUEUED)] * 2, QUEUED)

    assert [progress.can_run(GO, SHOWN) or progress.report.error for _ in range(3)] == ["", "", STUCK]


@pytest.mark.parametrize("steps", [
    [(PRESS, QUEUED), (WAITED, QUEUED), (PRESS, page("Go", texts=["Sent"])), (WAITED, page("Go", texts=["Sent"]))],
    [(PRESS, QUEUED), (WAITED, QUEUED)],
    [(PRESS, QUEUED), (WAITED, QUEUED), ('press #2 (button "Shipments")', QUEUED), (WAITED, QUEUED)],
    [(PRESS, QUEUED), (PRESS, QUEUED), (WAITED, QUEUED)],
])
def test_a_press_that_may_still_do_something_runs(steps: list) -> None:
    progress = follow(steps, QUEUED)

    assert progress.can_run(GO, SHOWN)


@pytest.mark.parametrize(("code", "request_said", "tries", "runs"), [
    ("en", "click the Go button five times, waiting a second between them", 8, 5),
    ("en", "press Go 5 times", 8, 5), ("es", "apretá Go cinco veces", 8, 5), ("es", "hacé clic en Go 4 veces", 8, 4),
    ("en", "press Go twenty five times", 27, 25), ("es", "apretá Go treinta y dos veces", 34, 32),
    ("en", "press Go several times", 8, 8), ("es", "apretá Go unas cuantas veces", 8, 8),
    ("en", "keep pressing Go", 8, 8), ("es", "apretá Go una y otra vez", 8, 8),
    ("en", "press Go until it says ready", 8, 8), ("es", "apretá Go hasta que diga listo", 8, 8),
    ("en", "press Go", 8, 2), ("es", "apretá Go y exportá 5 archivos", 8, 2), ("en", "press Go two times", 8, 2),
])
def test_a_press_runs_as_often_as_the_person_asked(code: str, request_said: str, tries: int, runs: int) -> None:
    progress, done = Progress(Report(code, request_said), [], None), 0
    progress.observe(QUEUED)

    for _ in range(tries):
        if progress.can_run(GO, SHOWN):
            run(progress, PRESS)
            progress.observe(QUEUED)
            done += 1
        progress.history.append(WAITED)
        progress.observe(QUEUED)

    assert done == runs


def test_a_count_the_person_gave_is_carried_out_whole_on_a_screen_that_does_not_change() -> None:
    session = ExportPanel(Counting(5))
    session.ex.confirmer, session.ex.review = "direct", SimpleNamespace(allows=lambda action, snapshot: True)

    report = session.handle("click the button five times, waiting a second between them", "en",
                            max_rounds=AutomaticTurns(30))

    assert session.ex.ran == ["press #1"] * 5 and report.error != STUCK


def test_a_press_that_ran_before_another_one_is_kept_back_too_once_it_repeats_in_vain() -> None:
    other = ('press #2 (button "Shipments")', QUEUED)
    progress = follow([(PRESS, QUEUED), (WAITED, QUEUED), other, (WAITED, QUEUED), *[(PRESS, QUEUED), (WAITED, QUEUED)] * 2],
                      QUEUED)

    assert not progress.can_run(GO, SHOWN) and not progress.report.error


def test_a_task_on_watch_may_press_as_often_as_it_needs() -> None:
    progress = follow([(PRESS, QUEUED), (WAITED, QUEUED)] * 2, QUEUED)
    progress.goes_on_watch()

    assert progress.can_run(GO, SHOWN)
