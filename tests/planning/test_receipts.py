from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.judge.schema import Evidence
from runtime.progress.messages import CONTROLS_CHANGED, NO_EFFECT
from runtime.progress.receipts import MOST_NAMED_CHARACTERS, receipt
from runtime.progress.tracker import Progress
from runtime.session_policy import log_fields
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import Planner

APP = {"name": "Lists", "bundle_id": "org.example.lists", "pid": 7}
DELETE = Element(1, "AXButton", "button", "Delete", handle="delete")
MILK, BREAD = (Element(number, "AXRow", "row", name, handle=name) for number, name in ((2, "Milk"), (3, "Bread")))
MENU = Element(9, "AXMenuItem", "menuitem", "Delete", handle="menu")


def screen(*elements: Element, texts: tuple[str, ...] = (), **changes: object) -> Snapshot:
    return replace(Snapshot(dict(APP), "Shopping", list(elements), texts=list(texts)), **changes)


class DeletingBoard(JudgedBoard):
    """A list whose row goes away once the button is pressed, and whose judge reads the evidence."""

    seeing = True
    removed = MILK

    def _read_front(self, heard: object) -> Snapshot:
        rows = [row for row in (MILK, BREAD) if not self.ex.ran or row is not self.removed]

        return screen(DELETE, *rows, texts=(f"{len(rows)} things",))


class ReadingJudge(Judge):
    def __init__(self) -> None:
        super().__init__({"task_done": 0.95})
        self.evidence: list[Evidence] = []

    def decide(self, questions, evidence: Evidence, timeout_in_seconds: float):
        self.evidence.append(evidence)

        return super().decide(questions, evidence, timeout_in_seconds)


def judged(reply: str, board: type[DeletingBoard] = DeletingBoard) -> tuple[str, DeletingBoard]:
    judge = ReadingJudge()
    session = board(Planner([reply, "done"]), judge)
    session.reported = session.handle("delete the milk", "en")

    return judge.evidence[0].text, session


def test_the_check_of_the_end_is_told_what_went_away() -> None:
    evidence, _ = judged("press #1\ndone")

    assert 'press #1 -> done; ' in evidence and 'no longer shown: row "Milk"' in evidence


def test_the_check_of_the_end_is_told_that_something_else_went_away() -> None:
    evidence, _ = judged("press #1\ndone", type("WrongBoard", (DeletingBoard,), {"removed": BREAD}))

    assert 'no longer shown: row "Bread"' in evidence and 'no longer shown: row "Milk"' not in evidence


def test_the_check_of_the_end_is_told_that_a_step_changed_nothing() -> None:
    evidence, _ = judged("press #1", type("StillBoard", (DeletingBoard,), {"removed": None}))

    assert "Nothing changed on the screen" in evidence and "no longer shown" not in evidence


def test_the_check_of_the_end_does_not_see_what_the_planner_claims() -> None:
    evidence, _ = judged('press #1\nanswer "I deleted the milk for good."\ndone')

    assert "for good" not in evidence and "press #1" in evidence


def test_what_went_away_stays_out_of_a_log_without_words() -> None:
    _, session = judged("press #1\ndone")

    assert "Milk" in session.reported.actions[0]["effect"]
    assert "Milk" not in str(log_fields(session.reported, include_words=False))


def test_what_a_menu_covered_is_not_taken_for_gone() -> None:
    told = receipt(CONTROLS_CHANGED, screen(DELETE, MILK), screen(MENU, context_menu=True))

    assert "no longer shown" not in told


def test_what_an_item_of_a_menu_took_away_is_told() -> None:
    report = Report(lang="en", transcript="delete the milk")
    progress = Progress(report, [], None)
    menu = screen(MENU, context_menu=True)
    for line, shown in (("menu #2", screen(DELETE, MILK, BREAD)), ("press #9", menu)):
        progress.observe(shown)
        report.actions.append({"line": line, "status": "done"})
        progress.history.append(line)
        progress.applied(parse_line(line), shown, entry=len(progress.history) - 1)

    progress.observe(screen(DELETE, BREAD))

    assert 'no longer shown: row "Milk"' in report.actions[1]["effect"]


def test_another_screen_does_not_list_all_that_the_last_one_had() -> None:
    rows = [Element(number, "AXRow", "row", f"Thing {number}", handle=number) for number in range(1, 20)]

    told = receipt(CONTROLS_CHANGED, screen(*rows), screen(DELETE, window="Trash"))

    assert 'no longer shown: window "Shopping"' in told and "Thing" not in told


def test_another_app_says_only_what_changed() -> None:
    assert receipt(CONTROLS_CHANGED, screen(MILK), screen(app={"bundle_id": "org.example.other"})) == (
        "Controls or their state changed")


@pytest.mark.parametrize("before", [None, screen(DELETE, MILK)])
def test_a_step_with_nothing_to_name_says_what_was_concluded(before: Snapshot | None) -> None:
    assert receipt(NO_EFFECT, before, screen(DELETE, MILK)) == "Nothing changed on the screen"


def test_what_is_named_is_kept_short() -> None:
    told = receipt(CONTROLS_CHANGED, screen(texts=("a long text " * 40,)), screen())

    assert len(told) < MOST_NAMED_CHARACTERS + 60
