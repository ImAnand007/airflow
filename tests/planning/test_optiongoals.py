from __future__ import annotations

import pytest

from runtime.axtree import Element, Snapshot
from runtime.longtask import AutomaticTurns
from tests.planning.test_judging_completion import Judge, JudgedBoard
from tests.support.longtask_fakes import BoardSession, Planner

REQUEST = "choose Express as the Shipping Method"


class Shop(BoardSession):
    """A page whose shipping menu comes up with the first action and shows each option in turn."""

    options = ("Standard", "Express")

    def _read_front(self, heard: object) -> Snapshot:
        shown = super()._read_front(heard)
        steps = len(self.ex.ran)
        if steps:
            option = self.options[min(steps, len(self.options)) - 1]
            shown.elements.append(Element(40, "AXPopUpButton", "popup", "Shipping Method", value=option, handle="menu"))

        return shown


@pytest.mark.parametrize("lang, request_text", [
    ("es", "elegí una película en Netflix"),
    ("es", "seleccioná la primera foto en Fotos"),
    ("en", "pick a good laptop from the shop"),
    ("en", "select the first email in Mail"),
])
def test_choosing_something_in_a_place_ends_when_the_planner_is_done(lang: str, request_text: str) -> None:
    planner = Planner(["press #1\ndone"])

    report = BoardSession(planner).handle(request_text, lang, max_rounds=AutomaticTurns(8))

    assert report.finished and not report.error
    assert len(planner.turns) == 1


def test_choosing_something_in_a_place_is_checked_by_the_judge() -> None:
    planner, judge = Planner(["press #1\ndone"]), Judge({"task_done": 0.9})

    report = JudgedBoard(planner, judge).handle("select the first email in Mail", "en")

    assert report.finished and [name for name, _ in judge.asked] == ["task_done"]


def test_a_menu_that_shows_the_wrong_option_is_never_declared_done() -> None:
    session = Shop(Planner(["press #1\ndone", *["done"] * 6]), rounds=8)

    report = session.handle(REQUEST, "en")

    assert report.error and not report.finished


def test_a_menu_that_comes_up_later_ends_the_task_once_it_shows_the_option() -> None:
    session = Shop(Planner(["press #1", "press #2", "press #3"]), rounds=8)

    report = session.handle(REQUEST, "en")

    assert report.finished and session.ex.ran == ["press #1", "press #2"]
